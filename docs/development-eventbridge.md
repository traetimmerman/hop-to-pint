# Development EventBridge foundation

The PR 2 stack targets the approved development account in `us-east-1`. The application and templates use AWS environment references for the account. Supply the approved notification address through the `AlertEmail` CloudFormation parameter. Keep the account and recipient in deployment configuration. The stack has an unscheduled publisher and no queue consumer, so the smoke test can read deliveries directly.

## Costs and alerts

- The account-level AWS Budget tracks monthly development account spend. It emails at $15 and $25 of actual spend and at $25 of forecasted spend. It has no automatic spending actions.
- Two standard CloudWatch alarms watch the built-in `OnFailureDestinationDelivered` and `OnFailureDestinationFailed` metrics. Use the first to recover a dead-lettered event. Use the second to restore write access to the delivery DLQ and recover from bus history. Each evaluates whether at least one failure was reported in a five-minute period.
- CloudWatch publishes both alarms to one encrypted SNS topic. Confirm the email subscription after the approved deployment. CloudWatch requires a customer-managed key to publish to the encrypted topic. The initial key storage rate is $1 per month, plus applicable requests. [AWS alarm encryption guidance](https://repost.aws/knowledge-center/cloudwatch-configure-alarm-sns) · [AWS KMS pricing](https://aws.amazon.com/kms/pricing/)
- The publisher log group and the subscriber error log group have seven-day retention. Subscriber payload logging is limited to failed attempts for diagnosis.

## Development delivery check

Verify the AWS profile's account and Region first. Generate a run ID and pass it as CDK context to synthesize a stack with its own bus and queues.

```sh
run_id=$(uv run --locked python -c 'from uuid import uuid4; print(uuid4().hex)')
stack_name="HopToPintSmoke-$run_id"
npm exec --yes --package=aws-cdk@2.1149.0 -- \
  cdk diff "$stack_name" --context "smokeRunId=$run_id" --method=template --no-lookups
```

Use the same stack name and context for the approved deployment and teardown. Supply the approved `AlertEmail` parameter when deploying. Once the separate smoke-test approval is in place, read `PublisherName`, `EventBusArn`, `SubscriberArn`, and `WorkQueueUrl` from this stack's outputs and export them as `PUBLISHER_NAME`, `BUS_ARN`, `SUBSCRIBER_ARN`, and `WORK_QUEUE_URL`. Keep the stack free of other publication and consumer traffic.

Generate a complete-poll fixture and an otherwise valid EventBridge publication outside the NWS subscriber filter. Use the stack's run ID in both fixtures.

```sh
fixture_dir=$(mktemp -d)
uv run --locked python - "$fixture_dir" "$run_id" <<'PY'
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from hop_to_pint.domain.events import NWS_SOURCE, DomainEvent

fixture_dir = Path(sys.argv[1])
run_id = sys.argv[2]
scope = f"fixture:{run_id}"
now = datetime.now(UTC)
event = DomainEvent.create(
    source=NWS_SOURCE,
    event_type="nws.active_poll.completed",
    source_record_id=scope,
    source_revision=run_id,
    observed_at=now,
    ingested_at=now,
    payload={"scope": scope, "active_ids": []},
)
(fixture_dir / "match.json").write_text(json.dumps({"events": [event.to_dict()]}))
(fixture_dir / "control.json").write_text(json.dumps([{
    "Source": NWS_SOURCE,
    "DetailType": "nws.smoke.control",
    "Detail": json.dumps({"run_id": run_id}),
}]))
print(f"Run ID {run_id}, expected event ID {event.event_id}")
PY

aws lambda invoke --region us-east-1 --function-name "$PUBLISHER_NAME" \
  --payload "fileb://$fixture_dir/match.json" "$fixture_dir/result.json"
aws eventsv2 put-events --region us-east-1 --event-bus-arn "$BUS_ARN" \
  --entries "file://$fixture_dir/control.json"
aws sqs receive-message --region us-east-1 --queue-url "$WORK_QUEUE_URL" \
  --wait-time-seconds 20 --max-number-of-messages 10
```

1. Check that the Lambda response contains `PUBLISHED` for the fixture ID and that the direct publish returns `PUBLISHED` with zero failed entries. If you need to republish the fixtures, start a new smoke run with a new run ID and stack so deduplication and prior metric counts do not affect the result.
2. Long-poll the queue until the fixture arrives or the one-hour delivery window expires. Decode the message with `decode_sqs_body` and compare its domain ID and scope. Count repeated deliveries of the same domain ID as duplicates. Delete only receipts that belong to the verified fixture and record unexpected deliveries.
3. In `AWS/EventsV2`, verify that `FilterEvaluated` sums to two and `FilterMatched` sums to one for the run. Set the `EventBus` and `Subscriber` dimensions to the last two slash-separated segments of their respective ARNs, in `name/generated-id` form. Check the work queue for the excluded run marker during the approved observation window. Allow for CloudWatch metric availability before concluding the check. [AWS metric dimensions](https://docs.aws.amazon.com/us_en/eventbridge/latest/userguide/eb-custom-bus-observability.html#eb-custom-bus-observability-metrics)
4. Record publication outcomes, the verified SQS message identity, filter counts, and any failures. Tear down the isolated smoke resources per the approved deletion policy. Record the retained bus and DLQs for the development owner to clean up when there is no recovery work outstanding.

## Recovery

| Failure stage | Recovery path |
| --- | --- |
| Publisher request or failed entry | Check the response before retrying. Retry only failed entries with transient errors after backoff and preserve their domain IDs. Correct permanent errors first. If the request outcome is unknown, retry with the same IDs so deduplication can protect the retry. |
| Subscriber delivery | Restore the target or delivery permissions. Collect `failedMessages[].eventId` and `failedMessages[].timestamp` from the delivery DLQ records. Check the bus's `RetentionWindowStartTime` and use a separately authorized `POINT_IN_TIME` subscriber with start and end points covering those timestamps. Set a `SYSTEM_METADATA` filter on `aws:EventId` containing only those event IDs. Scope the replay subscriber's delivery role to its own subscriber name and target. After verifying delivery, delete the replay subscriber and remove the recovered records from the DLQ. |
| Queue processing | Once a consumer exists, fix its underlying error, verify the destination can drain, and start SQS redrive from the processing DLQ. Its messages carry the original bodies and their original SQS enqueue times count toward retention. |

The subscriber attempts delivery for up to one hour or ten retries. Under the proposed 72-hour acknowledgment and 24-hour repair targets, a seven-day bus leaves about 71 hours of buffer for a newly published event after those intervals. Check `ApproximateBacklogAge` during incident triage and use the actual history cutoff for the affected events. The work queue has five-day retention and the subscriber delivery and processing DLQs retain messages for six and fourteen days respectively. Review `cdk diff` before changing the subscriber or replacing the target since a subscriber created at `LATEST` skips older events. [EventBridge replay and recovery](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-custom-bus-retry.html) · [SQS dead-letter queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html)
