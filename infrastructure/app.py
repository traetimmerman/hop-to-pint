from pathlib import Path
from tempfile import TemporaryDirectory

from aws_cdk import App, Stack, aws_iam, aws_logs
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

from infrastructure.publisher_asset import build_publisher_archive


class PublisherStack(Stack):
    """Define the unscheduled publisher scaffold."""

    def __init__(
        self, scope: Construct, construct_id: str, publisher_archive: Path
    ) -> None:
        super().__init__(scope, construct_id)
        log_group = aws_logs.LogGroup(
            self, "PublisherLogs", retention=aws_logs.RetentionDays.ONE_WEEK
        )
        role = aws_iam.Role(
            self,
            "PublisherRole",
            assumed_by=aws_iam.ServicePrincipal("lambda.amazonaws.com"),
        )
        log_group.grants.write(role)
        lambda_.Function(
            self,
            "Publisher",
            runtime=lambda_.Runtime.PYTHON_3_15,
            handler="hop_to_pint.entrypoints.publisher.handler",
            code=lambda_.Code.from_asset(str(publisher_archive)),
            log_group=log_group,
            role=role,
        )


def main() -> None:
    """Build the publisher asset and synthesize the CDK app."""
    app = App()
    with TemporaryDirectory(prefix="hop-to-pint-cdk-") as temporary:
        publisher_archive = Path(temporary) / "publisher.zip"
        build_publisher_archive(publisher_archive)
        PublisherStack(app, "HopToPint", publisher_archive)
        app.synth()


if __name__ == "__main__":
    main()
