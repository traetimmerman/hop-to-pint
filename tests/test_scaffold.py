import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from aws_cdk import App, Stack
from aws_cdk.assertions import Match, Template
from aws_cdk.aws_eventsv2 import CfnEventBus, CfnSubscriber

from infrastructure.app import PublisherStack
from infrastructure.publisher_asset import build_publisher_archive


@pytest.fixture(scope="module")
def publisher_archive(tmp_path_factory: pytest.TempPathFactory) -> Path:
    archive = tmp_path_factory.mktemp("publisher") / "publisher.zip"
    build_publisher_archive(archive)
    return archive


def test_publisher_stack_configures_runtime_and_scoped_logs(
    publisher_archive: Path, tmp_path: Path
) -> None:
    app = App(outdir=str(tmp_path))
    template = Template.from_stack(PublisherStack(app, "Scaffold", publisher_archive))

    template.resource_count_is("AWS::Lambda::Function", 1)
    template.resource_count_is("AWS::Logs::LogGroup", 1)
    template.has_resource_properties("AWS::Logs::LogGroup", {"RetentionInDays": 7})
    log_group_id = next(iter(template.find_resources("AWS::Logs::LogGroup")))
    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Runtime": "python3.15",
            "Handler": "hop_to_pint.entrypoints.publisher.handler",
            "Code": {"S3Key": Match.string_like_regexp(r"\.zip$")},
            "LoggingConfig": {"LogGroup": {"Ref": log_group_id}},
        },
    )
    template.has_resource_properties(
        "AWS::IAM::Role", {"ManagedPolicyArns": Match.absent()}
    )
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                        "Resource": {"Fn::GetAtt": [log_group_id, "Arn"]},
                    },
                ],
            },
        },
    )
    template.resource_count_is("AWS::EventsV2::EventBus", 0)
    template.resource_count_is("AWS::EventsV2::Subscriber", 0)


def test_locked_cdk_library_synthesizes_eventbridge_v2_resources(
    tmp_path: Path,
) -> None:
    stack = Stack(App(outdir=str(tmp_path)), "EventBridgeV2Fixture")
    bus = CfnEventBus(stack, "Bus", name="scaffold-check")
    target_arn = "arn:aws:sqs:us-east-1:111122223333:scaffold-check"
    role_arn = "arn:aws:iam::111122223333:role/scaffold-check"
    CfnSubscriber(
        stack,
        "Subscriber",
        name="scaffold-check",
        event_bus_arn=bus.ref,
        invoke_configuration=CfnSubscriber.InvokeConfigurationProperty(
            target_arn=target_arn,
            role_arn=role_arn,
        ),
    )

    template = Template.from_stack(stack)
    template.has_resource_properties(
        "AWS::EventsV2::EventBus", {"Name": "scaffold-check"}
    )
    template.has_resource_properties(
        "AWS::EventsV2::Subscriber",
        {
            "Name": "scaffold-check",
            "EventBusArn": {"Ref": "Bus"},
            "InvokeConfiguration": {"RoleArn": role_arn, "TargetArn": target_arn},
        },
    )


def test_publisher_archive_runs_with_the_locked_eventbridge_v2_sdk(
    publisher_archive: Path, tmp_path: Path
) -> None:
    with ZipFile(publisher_archive) as archive:
        members = archive.namelist()
        assert "hop_to_pint/entrypoints/publisher.py" in members
        assert "boto3/__init__.py" in members
        assert "botocore/__init__.py" in members
        assert not any(
            name.startswith(
                ("aws_cdk/", "constructs/", "jsii/", "pytest/", "ruff/", "mypy/")
            )
            for name in members
        )
        archive.extractall(tmp_path)

    # The extracted archive must work independently of the development environment.
    verification = """
from importlib.metadata import version

from boto3 import Session

from hop_to_pint.entrypoints.publisher import handler

assert version("boto3") == version("botocore") == "1.44.20"
session = Session(
    aws_access_key_id="testing", aws_secret_access_key="testing", region_name="us-east-1"
)
client = session.client("eventbridgev2")
try:
    assert callable(client.put_events)
    model = client.meta.service_model.operation_model("PutEvents")
    assert "Entries" in model.input_shape.members
    assert "FailedEntryCount" in model.output_shape.members
    assert handler({}, None) == {"status": "scaffold"}
finally:
    client.close()
"""
    aws_env = {
        key: value for key, value in os.environ.items() if not key.startswith("AWS_")
    }
    aws_env.update(
        AWS_CONFIG_FILE=str(tmp_path / "aws-config"),
        AWS_SHARED_CREDENTIALS_FILE=str(tmp_path / "aws-credentials"),
        AWS_EC2_METADATA_DISABLED="true",
    )
    subprocess.run(
        [sys.executable, "-ES", "-c", verification],
        cwd=tmp_path,
        env=aws_env,
        check=True,
    )


def test_publisher_archive_is_reproducible(
    publisher_archive: Path, tmp_path: Path
) -> None:
    repeated_archive = tmp_path / "publisher.zip"
    build_publisher_archive(repeated_archive)

    assert repeated_archive.read_bytes() == publisher_archive.read_bytes()
