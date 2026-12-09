from aws_cdk import (
    ArnFormat,
    Duration,
    Fn,
    Names,
    RemovalPolicy,
    Stack,
    aws_budgets,
    aws_cloudwatch,
    aws_cloudwatch_actions,
    aws_iam,
    aws_kms,
    aws_logs,
    aws_sns,
    aws_sns_subscriptions,
)
from constructs import Construct


def configure_monitoring(
    scope: Construct, bus_arn: str, subscriber_arn: str, alert_email: str
) -> None:
    """Configure development delivery logs, alarms and budget notices."""
    _configure_subscriber_logs(scope, subscriber_arn)
    _configure_delivery_alarms(scope, bus_arn, subscriber_arn, alert_email)
    _configure_budget(scope, alert_email)


def _configure_subscriber_logs(scope: Construct, subscriber_arn: str) -> None:
    stack = Stack.of(scope)
    name = Names.unique_resource_name(scope, max_length=42, separator="-")
    log_group = aws_logs.LogGroup(
        scope,
        "SubscriberLogs",
        log_group_name=f"/aws/vendedlogs/{name}-subscriber",
        retention=aws_logs.RetentionDays.ONE_WEEK,
        removal_policy=RemovalPolicy.DESTROY,
    )
    source = aws_logs.CfnDeliverySource(
        scope,
        "SubscriberLogSource",
        name=f"{name}-subscriber",
        resource_arn=subscriber_arn,
        log_type="ERROR_LOGS",
    )
    log_group_arn = stack.format_arn(
        service="logs",
        resource="log-group",
        resource_name=log_group.log_group_name,
        arn_format=ArnFormat.COLON_RESOURCE_NAME,
    )
    destination = aws_logs.CfnDeliveryDestination(
        scope,
        "SubscriberLogDestination",
        name=f"{name}-subscriber",
        destination_resource_arn=log_group_arn,
        delivery_destination_type="CWL",
    )
    aws_logs.CfnDelivery(
        scope,
        "SubscriberLogDelivery",
        delivery_source_name=source.ref,
        delivery_destination_arn=destination.attr_arn,
    )


def _configure_delivery_alarms(
    scope: Construct, bus_arn: str, subscriber_arn: str, alert_email: str
) -> None:
    stack = Stack.of(scope)
    names = {
        "OnFailureDestinationDelivered": f"{stack.stack_name}-delivery-dead-lettered",
        "OnFailureDestinationFailed": f"{stack.stack_name}-delivery-dlq-write-failed",
    }
    alarm_arns = [
        stack.format_arn(
            service="cloudwatch",
            resource="alarm",
            resource_name=name,
            arn_format=ArnFormat.COLON_RESOURCE_NAME,
        )
        for name in names.values()
    ]
    source_conditions = {
        "StringEquals": {"aws:SourceAccount": stack.account},
        "ArnEquals": {"aws:SourceArn": alarm_arns},
    }
    cloudwatch = aws_iam.ServicePrincipal("cloudwatch.amazonaws.com")
    key = aws_kms.Key(scope, "AlarmTopicKey", removal_policy=RemovalPolicy.DESTROY)
    key.add_to_resource_policy(
        aws_iam.PolicyStatement(
            principals=[cloudwatch],
            actions=["kms:Decrypt", "kms:GenerateDataKey*"],
            resources=["*"],
            conditions=source_conditions,
        )
    )
    topic = aws_sns.Topic(scope, "AlarmTopic", master_key=key, enforce_ssl=True)
    publish_permission = topic.add_to_resource_policy(
        aws_iam.PolicyStatement(
            principals=[cloudwatch],
            actions=["sns:Publish"],
            resources=[topic.topic_arn],
            conditions=source_conditions,
        )
    )
    topic.add_subscription(aws_sns_subscriptions.EmailSubscription(alert_email))
    action = aws_cloudwatch_actions.SnsAction(topic)
    dimensions = {
        "EventBus": _metric_dimension(bus_arn),
        "Subscriber": _metric_dimension(subscriber_arn),
    }
    for metric_name, alarm_name in names.items():
        alarm = aws_cloudwatch.Alarm(
            scope,
            metric_name,
            alarm_name=alarm_name,
            metric=aws_cloudwatch.Metric(
                namespace="AWS/EventsV2",
                metric_name=metric_name,
                dimensions_map=dimensions,
                period=Duration.minutes(5),
                statistic="Sum",
            ),
            evaluation_periods=1,
            threshold=1,
            comparison_operator=aws_cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=aws_cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        alarm.add_alarm_action(action)
        if publish_permission.policy_dependable is not None:
            alarm.node.add_dependency(publish_permission.policy_dependable)


def _metric_dimension(resource_arn: str) -> str:
    # EventsV2 publishes subscriber metrics under the resource name and generated ID.
    segments = Fn.split("/", resource_arn)
    return Fn.join("/", [Fn.select(1, segments), Fn.select(2, segments)])


def _configure_budget(scope: Construct, alert_email: str) -> None:
    budget = aws_budgets.CfnBudget
    subscriber = budget.SubscriberProperty(
        address=alert_email, subscription_type="EMAIL"
    )
    budget(
        scope,
        "DevelopmentBudget",
        budget=budget.BudgetDataProperty(
            budget_name=f"{Stack.of(scope).stack_name}-development",
            budget_type="COST",
            time_unit="MONTHLY",
            budget_limit=budget.SpendProperty(amount=25, unit="USD"),
        ),
        notifications_with_subscribers=[
            budget.NotificationWithSubscribersProperty(
                notification=budget.NotificationProperty(
                    comparison_operator="GREATER_THAN",
                    notification_type=notification_type,
                    threshold=amount,
                    threshold_type="ABSOLUTE_VALUE",
                ),
                subscribers=[subscriber],
            )
            for notification_type, amount in (
                ("ACTUAL", 15),
                ("ACTUAL", 25),
                ("FORECASTED", 25),
            )
        ],
    )
