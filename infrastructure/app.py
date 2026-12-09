import re
from pathlib import Path
from tempfile import TemporaryDirectory

from aws_cdk import App, CfnOutput, CfnParameter, Duration, Stack, aws_iam, aws_logs
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

from hop_to_pint.domain.events import NWS_SOURCE
from infrastructure.event_bus import AlertEventBus
from infrastructure.monitoring import configure_monitoring
from infrastructure.publisher_asset import build_publisher_archive


class PublisherStack(Stack):
    """Define the publisher and its development delivery infrastructure."""

    def __init__(
        self, scope: Construct, construct_id: str, publisher_archive: Path
    ) -> None:
        super().__init__(scope, construct_id)
        alert_email = CfnParameter(
            self,
            "AlertEmail",
            type="String",
            no_echo=True,
            allowed_pattern=r"[^@\s]+@[^@\s]+",
            description="Email address for development delivery and budget alerts",
        )
        event_bus = AlertEventBus(self, "AlertEventBus")
        bus_arn = event_bus.bus.attr_event_bus_arn
        subscriber_arn = event_bus.subscriber.attr_subscriber_arn
        configure_monitoring(self, bus_arn, subscriber_arn, alert_email.value_as_string)
        log_group = aws_logs.LogGroup(
            self, "PublisherLogs", retention=aws_logs.RetentionDays.ONE_WEEK
        )
        role = aws_iam.Role(
            self,
            "PublisherRole",
            assumed_by=aws_iam.ServicePrincipal("lambda.amazonaws.com"),
        )
        log_group.grants.write(role)
        role.add_to_policy(
            aws_iam.PolicyStatement(
                actions=["events:PutEvents"],
                resources=[bus_arn],
                conditions={"StringEquals": {"events:source": NWS_SOURCE}},
            )
        )
        publisher = lambda_.Function(
            self,
            "Publisher",
            runtime=lambda_.Runtime.PYTHON_3_15,
            timeout=Duration.seconds(30),
            handler="hop_to_pint.entrypoints.publisher.handler",
            code=lambda_.Code.from_asset(str(publisher_archive)),
            environment={"EVENT_BUS_ARN": bus_arn},
            log_group=log_group,
            logging_format=lambda_.LoggingFormat.JSON,
            role=role,
        )
        CfnOutput(self, "PublisherName", value=publisher.function_name)
        CfnOutput(self, "EventBusArn", value=bus_arn)
        CfnOutput(self, "SubscriberArn", value=subscriber_arn)
        CfnOutput(self, "WorkQueueUrl", value=event_bus.work_queue.queue_url)
        CfnOutput(self, "DeliveryDlqUrl", value=event_bus.delivery_dlq.queue_url)
        CfnOutput(self, "ProcessingDlqUrl", value=event_bus.processing_dlq.queue_url)


def main() -> None:
    """Build the publisher asset and synthesize the CDK app."""
    app = App()
    stack_id = "HopToPint"
    smoke_run_id: object = app.node.try_get_context("smokeRunId")
    if smoke_run_id is not None:
        if not isinstance(smoke_run_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", smoke_run_id
        ):
            raise ValueError("smokeRunId must be 32 lowercase hex characters")
        stack_id = f"HopToPintSmoke-{smoke_run_id}"

    with TemporaryDirectory(prefix="hop-to-pint-cdk-") as temporary:
        publisher_archive = Path(temporary) / "publisher.zip"
        build_publisher_archive(publisher_archive)
        PublisherStack(app, stack_id, publisher_archive)
        app.synth()


if __name__ == "__main__":
    main()
