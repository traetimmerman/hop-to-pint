import json

from aws_cdk import ArnFormat, Duration, Names, RemovalPolicy, Stack, aws_iam, aws_sqs
from aws_cdk.aws_eventsv2 import CfnEventBus, CfnSubscriber
from constructs import Construct

from hop_to_pint.domain.events import NWS_DETAIL_TYPES, NWS_SOURCE


class AlertEventBus(Construct):
    """Deliver NWS events to the work queue and retain them for recovery."""

    def __init__(self, scope: Construct, construct_id: str) -> None:
        super().__init__(scope, construct_id)
        stack = Stack.of(self)
        name = Names.unique_resource_name(self, max_length=65, separator="-")
        subscriber_name = f"{name}-nws"
        work_name = f"{name}-work"

        self.bus = CfnEventBus(
            self,
            "Bus",
            name=f"{name}-bus",
            storage_configuration=CfnEventBus.StorageConfigurationProperty(
                retention_period_in_days=7
            ),
        )
        self.bus.apply_removal_policy(RemovalPolicy.RETAIN)
        self.delivery_dlq = aws_sqs.Queue(
            self,
            "DeliveryDLQ",
            encryption=aws_sqs.QueueEncryption.SQS_MANAGED,
            enforce_ssl=True,
            retention_period=Duration.days(6),
            removal_policy=RemovalPolicy.RETAIN,
            redrive_allow_policy=aws_sqs.RedriveAllowPolicy(
                redrive_permission=aws_sqs.RedrivePermission.DENY_ALL
            ),
        )
        # SQS requires the source ARN on the DLQ, which the source queue already references.
        work_source = aws_sqs.Queue.from_queue_arn(
            self, "WorkSource", stack.format_arn(service="sqs", resource=work_name)
        )
        self.processing_dlq = aws_sqs.Queue(
            self,
            "ProcessingDLQ",
            encryption=aws_sqs.QueueEncryption.SQS_MANAGED,
            enforce_ssl=True,
            retention_period=Duration.days(14),
            removal_policy=RemovalPolicy.RETAIN,
            redrive_allow_policy=aws_sqs.RedriveAllowPolicy(
                source_queues=[work_source]
            ),
        )
        self.work_queue = aws_sqs.Queue(
            self,
            "Work",
            queue_name=work_name,
            encryption=aws_sqs.QueueEncryption.SQS_MANAGED,
            enforce_ssl=True,
            retention_period=Duration.days(5),
            dead_letter_queue=aws_sqs.DeadLetterQueue(
                queue=self.processing_dlq, max_receive_count=5
            ),
        )

        subscriber_arn_pattern = stack.format_arn(
            service="events",
            resource="subscriber",
            resource_name=f"{subscriber_name}/*",
            arn_format=ArnFormat.SLASH_RESOURCE_NAME,
        )
        role = aws_iam.Role(
            self,
            "DeliveryRole",
            assumed_by=aws_iam.ServicePrincipal(
                "events.amazonaws.com",
                conditions={
                    "StringEquals": {"aws:SourceAccount": stack.account},
                    "ArnLike": {"aws:SourceArn": subscriber_arn_pattern},
                },
            ),
            inline_policies={
                "QueueDelivery": aws_iam.PolicyDocument(
                    statements=[
                        aws_iam.PolicyStatement(
                            actions=["sqs:SendMessage"],
                            resources=[
                                self.work_queue.queue_arn,
                                self.delivery_dlq.queue_arn,
                            ],
                        )
                    ]
                )
            },
        )
        self.subscriber = CfnSubscriber(
            self,
            "Subscriber",
            name=subscriber_name,
            event_bus_arn=self.bus.attr_event_bus_arn,
            type="UNORDERED",
            state="RUNNING",
            starting_position="LATEST",
            filter_configuration=CfnSubscriber.FilterConfigurationProperty(
                filters=[
                    CfnSubscriber.FilterProperty(
                        scope="DATA",
                        pattern=json.dumps(
                            {
                                "source": [NWS_SOURCE],
                                "detail-type": sorted(NWS_DETAIL_TYPES),
                            }
                        ),
                    )
                ]
            ),
            transformer=CfnSubscriber.TransformerProperty(type="RAW"),
            invoke_configuration=CfnSubscriber.InvokeConfigurationProperty(
                role_arn=role.role_arn, target_arn=self.work_queue.queue_arn
            ),
            on_failure_configuration=CfnSubscriber.OnFailureConfigurationProperty(
                arn=self.delivery_dlq.queue_arn
            ),
            retry_policy=CfnSubscriber.RetryPolicyProperty(
                retry_strategy="ALL",
                max_retry_attempts=10,
                max_event_age_in_seconds=3600,
            ),
            log_configuration=CfnSubscriber.LogConfigurationProperty(
                level="ERROR", include_payload="ON_ERROR_ONLY"
            ),
        )
