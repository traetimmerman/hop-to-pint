import json
from pathlib import Path

import pytest
from aws_cdk import App, Stack
from aws_cdk.assertions import Template

from infrastructure.event_bus import AlertEventBus


@pytest.fixture
def template(tmp_path: Path) -> Template:
    stack = Stack(App(outdir=str(tmp_path)), "AlertTest")
    AlertEventBus(stack, "AlertEventBus")
    return Template.from_stack(stack)


def _queue_id(template: Template, retention_days: int) -> str:
    return template.get_resource_id(
        "AWS::SQS::Queue",
        {"Properties": {"MessageRetentionPeriod": retention_days * 86400}},
    )


def _regional_arn(service: str, resource: str) -> dict[str, list[object]]:
    return {
        "Fn::Join": [
            "",
            [
                "arn:",
                {"Ref": "AWS::Partition"},
                f":{service}:",
                {"Ref": "AWS::Region"},
                ":",
                {"Ref": "AWS::AccountId"},
                f":{resource}",
            ],
        ]
    }


def test_bus_history_and_queue_recovery_windows(template: Template) -> None:
    retained = {"DeletionPolicy": "Retain", "UpdateReplacePolicy": "Retain"}
    template.has_resource(
        "AWS::EventsV2::EventBus",
        {
            **retained,
            "Properties": {"StorageConfiguration": {"RetentionPeriodInDays": 7}},
        },
    )
    template.resource_count_is("AWS::SQS::Queue", 3)
    work = _queue_id(template, 5)
    processing = _queue_id(template, 14)
    work_name = template.find_resources("AWS::SQS::Queue")[work]["Properties"][
        "QueueName"
    ]

    template.has_resource_properties(
        "AWS::SQS::Queue",
        {
            "QueueName": work_name,
            "RedrivePolicy": {
                "maxReceiveCount": 5,
                "deadLetterTargetArn": {"Fn::GetAtt": [processing, "Arn"]},
            },
        },
    )
    for days in (6, 14):
        template.has_resource(
            "AWS::SQS::Queue",
            {**retained, "Properties": {"MessageRetentionPeriod": days * 86400}},
        )
    redrive = template.find_resources("AWS::SQS::Queue")[processing]["Properties"][
        "RedriveAllowPolicy"
    ]
    assert redrive == {
        "redrivePermission": "byQueue",
        "sourceQueueArns": [_regional_arn("sqs", work_name)],
    }


def test_queues_encrypt_messages_and_require_tls(template: Template) -> None:
    for logical_id, queue in template.find_resources("AWS::SQS::Queue").items():
        assert queue["Properties"]["SqsManagedSseEnabled"] is True
        assert not queue["Properties"].get("FifoQueue", False)
        template.has_resource_properties(
            "AWS::SQS::QueuePolicy",
            {
                "Queues": [{"Ref": logical_id}],
                "PolicyDocument": {
                    "Statement": [
                        {
                            "Principal": {"AWS": "*"},
                            "Effect": "Deny",
                            "Action": "sqs:*",
                            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                            "Resource": {"Fn::GetAtt": [logical_id, "Arn"]},
                        }
                    ]
                },
            },
        )


def test_subscriber_routes_only_the_nws_contract_to_its_work_queue(
    template: Template,
) -> None:
    bus = template.get_resource_id("AWS::EventsV2::EventBus")
    role = template.get_resource_id("AWS::IAM::Role")
    work = _queue_id(template, 5)
    delivery = _queue_id(template, 6)
    template.has_resource_properties(
        "AWS::EventsV2::Subscriber",
        {
            "EventBusArn": {"Fn::GetAtt": [bus, "EventBusArn"]},
            "Type": "UNORDERED",
            "State": "RUNNING",
            "StartingPosition": "LATEST",
            "Transformer": {"Type": "RAW"},
            "InvokeConfiguration": {
                "RoleArn": {"Fn::GetAtt": [role, "Arn"]},
                "TargetArn": {"Fn::GetAtt": [work, "Arn"]},
            },
            "OnFailureConfiguration": {"Arn": {"Fn::GetAtt": [delivery, "Arn"]}},
            "RetryPolicy": {
                "RetryStrategy": "ALL",
                "MaxRetryAttempts": 10,
                "MaxEventAgeInSeconds": 3600,
            },
            "LogConfiguration": {"Level": "ERROR", "IncludePayload": "ON_ERROR_ONLY"},
        },
    )
    subscriber = next(
        iter(template.find_resources("AWS::EventsV2::Subscriber").values())
    )
    filters = subscriber["Properties"]["FilterConfiguration"]["Filters"]
    assert len(filters) == 1 and filters[0]["Scope"] == "DATA"
    pattern = json.loads(filters[0]["Pattern"])
    assert pattern["source"] == ["hop-to-pint.nws"]
    assert sorted(pattern["detail-type"]) == [
        "nws.active_poll.completed",
        "nws.alert.cancelled",
        "nws.alert.observed",
    ]


def test_delivery_role_trusts_the_named_subscriber_and_sends_to_two_queues(
    template: Template,
) -> None:
    subscriber = next(
        iter(template.find_resources("AWS::EventsV2::Subscriber").values())
    )
    name = subscriber["Properties"]["Name"]
    work = _queue_id(template, 5)
    delivery = _queue_id(template, 6)
    role = next(iter(template.find_resources("AWS::IAM::Role").values()))["Properties"]
    assert role["AssumeRolePolicyDocument"]["Statement"] == [
        {
            "Principal": {"Service": "events.amazonaws.com"},
            "Effect": "Allow",
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {"aws:SourceAccount": {"Ref": "AWS::AccountId"}},
                "ArnLike": {
                    "aws:SourceArn": _regional_arn("events", f"subscriber/{name}/*")
                },
            },
        }
    ]
    assert "ManagedPolicyArns" not in role
    assert len(role["Policies"]) == 1
    assert role["Policies"][0]["PolicyDocument"]["Statement"] == [
        {
            "Action": "sqs:SendMessage",
            "Effect": "Allow",
            "Resource": [
                {"Fn::GetAtt": [work, "Arn"]},
                {"Fn::GetAtt": [delivery, "Arn"]},
            ],
        }
    ]
