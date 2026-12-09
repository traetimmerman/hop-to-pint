from pathlib import Path

import pytest
from aws_cdk import App, CfnParameter, Fn, Stack
from aws_cdk.assertions import Match, Template

from infrastructure.monitoring import configure_monitoring

BUS_ARN = "arn:${AWS::Partition}:events:${AWS::Region}:${AWS::AccountId}:event-busv2/test/bus-id"
SUBSCRIBER_ARN = "arn:${AWS::Partition}:events:${AWS::Region}:${AWS::AccountId}:subscriber/test/subscriber-id"


@pytest.fixture
def template(tmp_path: Path) -> Template:
    stack = Stack(App(outdir=str(tmp_path)), "MonitoringTest")
    alert_email = CfnParameter(stack, "AlertEmail", no_echo=True)
    configure_monitoring(
        stack, Fn.sub(BUS_ARN), Fn.sub(SUBSCRIBER_ARN), alert_email.value_as_string
    )
    return Template.from_stack(stack)


def test_delivery_logs_are_wired_with_seven_days_retention(template: Template) -> None:
    template.has_resource_properties(
        "AWS::Logs::LogGroup",
        {
            "LogGroupName": Match.string_like_regexp(r"^/aws/vendedlogs/"),
            "RetentionInDays": 7,
        },
    )
    source = template.get_resource_id("AWS::Logs::DeliverySource")
    destination = template.get_resource_id("AWS::Logs::DeliveryDestination")
    template.has_resource_properties(
        "AWS::Logs::DeliverySource",
        {"ResourceArn": {"Fn::Sub": SUBSCRIBER_ARN}, "LogType": "ERROR_LOGS"},
    )
    template.has_resource_properties(
        "AWS::Logs::DeliveryDestination", {"DeliveryDestinationType": "CWL"}
    )
    template.has_resource_properties(
        "AWS::Logs::Delivery",
        {
            "DeliverySourceName": {"Ref": source},
            "DeliveryDestinationArn": {"Fn::GetAtt": [destination, "Arn"]},
        },
    )


def test_two_builtin_delivery_alarms_use_encrypted_email_notifications(
    template: Template,
) -> None:
    template.resource_count_is("AWS::CloudWatch::Alarm", 2)
    topic = template.get_resource_id("AWS::SNS::Topic")
    key = template.get_resource_id("AWS::KMS::Key")
    template.has_resource_properties(
        "AWS::SNS::Topic", {"KmsMasterKeyId": {"Fn::GetAtt": [key, "Arn"]}}
    )
    template.has_resource_properties(
        "AWS::SNS::Subscription",
        {
            "TopicArn": {"Ref": topic},
            "Protocol": "email",
            "Endpoint": {"Ref": "AlertEmail"},
        },
    )
    for metric in ("OnFailureDestinationDelivered", "OnFailureDestinationFailed"):
        template.has_resource_properties(
            "AWS::CloudWatch::Alarm",
            {
                "Namespace": "AWS/EventsV2",
                "MetricName": metric,
                "Dimensions": Match.array_with(
                    [
                        {"Name": "EventBus", "Value": _metric_dimension(BUS_ARN)},
                        {
                            "Name": "Subscriber",
                            "Value": _metric_dimension(SUBSCRIBER_ARN),
                        },
                    ]
                ),
                "AlarmActions": [{"Ref": topic}],
                "Threshold": 1,
                "Period": 300,
                "Statistic": "Sum",
                "TreatMissingData": "notBreaching",
            },
        )
    template.has_resource_properties(
        "AWS::KMS::Key",
        {
            "KeyPolicy": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Principal": {"Service": "cloudwatch.amazonaws.com"},
                                "Action": ["kms:Decrypt", "kms:GenerateDataKey*"],
                            }
                        )
                    ]
                )
            }
        },
    )
    template.has_resource_properties(
        "AWS::SNS::TopicPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Principal": {"Service": "cloudwatch.amazonaws.com"},
                                "Action": "sns:Publish",
                                "Resource": {"Ref": topic},
                            }
                        )
                    ]
                )
            }
        },
    )


def _metric_dimension(arn: str) -> dict[str, object]:
    segments = {"Fn::Split": ["/", {"Fn::Sub": arn}]}
    return {
        "Fn::Join": [
            "/",
            [{"Fn::Select": [1, segments]}, {"Fn::Select": [2, segments]}],
        ]
    }


def test_budget_uses_the_approved_actual_and_forecast_thresholds(
    template: Template,
) -> None:
    template.has_resource_properties(
        "AWS::Budgets::Budget",
        {
            "Budget": {
                "BudgetType": "COST",
                "TimeUnit": "MONTHLY",
                "BudgetLimit": {"Amount": 25, "Unit": "USD"},
            },
            "NotificationsWithSubscribers": [
                {
                    "Notification": {
                        "NotificationType": kind,
                        "Threshold": amount,
                        "ThresholdType": "ABSOLUTE_VALUE",
                        "ComparisonOperator": "GREATER_THAN",
                    },
                    "Subscribers": [
                        {"Address": {"Ref": "AlertEmail"}, "SubscriptionType": "EMAIL"}
                    ],
                }
                for kind, amount in (("ACTUAL", 15), ("ACTUAL", 25), ("FORECASTED", 25))
            ],
        },
    )
