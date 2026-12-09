import json
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol, cast

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]

from hop_to_pint.application.publisher import PublishResult
from hop_to_pint.domain.events import DomainEvent


class EventBridgeClient(Protocol):
    """The EventBridge V2 operation used by the publisher."""

    def put_events(
        self, *, EventBusArn: str, Entries: list[dict[str, object]]
    ) -> dict[str, object]:
        """Publish a batch to the specified V2 bus."""
        ...


@lru_cache(maxsize=1)
def eventbridge_client() -> EventBridgeClient:
    """Return the EventBridge V2 client reused by the publisher."""
    config = Config(
        connect_timeout=2,
        read_timeout=5,
        retries={"mode": "standard", "total_max_attempts": 3},
    )
    return cast(EventBridgeClient, boto3.client("eventbridgev2", config=config))


def _entry(event: DomainEvent) -> dict[str, object]:
    return {
        "Source": event.source,
        "DetailType": event.event_type,
        "Detail": json.dumps(
            event.to_dict(), ensure_ascii=False, separators=(",", ":")
        ),
        "Time": event.observed_at,
        "SystemMetadata": {"DeduplicationId": event.event_id},
    }


def _result(event: DomainEvent, item: object) -> PublishResult:
    if not isinstance(item, dict) or not item:
        raise RuntimeError("PutEvents returned an invalid result entry")
    success = item.get("SuccessCode")
    code = item.get("ErrorCode")
    message = item.get("ErrorMessage")
    if success in ("PUBLISHED", "DEDUPLICATED") and code is None and message is None:
        return PublishResult(event, success, None, None)
    if (
        success is None
        and isinstance(code, str)
        and code
        and (message is None or isinstance(message, str))
    ):
        return PublishResult(event, None, code, message)
    raise RuntimeError(
        "PutEvents returned an unrecognized or conflicting entry outcome"
    )


def publish_events(
    client: EventBridgeClient, bus_arn: str, events: Sequence[DomainEvent]
) -> tuple[PublishResult, ...]:
    """Publish one batch and associate each reported outcome with its domain event."""
    batch = tuple(events)
    if not 1 <= len(batch) <= 100:
        raise ValueError("PutEvents requires between 1 and 100 entries")
    response = client.put_events(
        EventBusArn=bus_arn, Entries=[_entry(event) for event in batch]
    )
    entries = response.get("Entries")
    if not isinstance(entries, list) or len(entries) != len(batch):
        raise RuntimeError("PutEvents result count disagrees with the request")
    results = tuple(
        _result(event, item) for event, item in zip(batch, entries, strict=True)
    )
    if "FailedEntryCount" in response:
        count = response["FailedEntryCount"]
        if type(count) is not int or count != sum(
            r.error_code is not None for r in results
        ):
            raise RuntimeError(
                "PutEvents FailedEntryCount disagrees with the entry results"
            )
    return results


def decode_sqs_body(body: str) -> DomainEvent:
    """Read the PutEvents envelope delivered to SQS by a RAW subscriber."""
    envelope = json.loads(body)
    if not isinstance(envelope, dict) or "detail" not in envelope:
        raise ValueError("expected a PutEvents JSON object in the SQS message body")
    event = DomainEvent.from_dict(envelope.get("detail"))
    if (
        envelope.get("source") != event.source
        or envelope.get("detail-type") != event.event_type
    ):
        raise ValueError("PutEvents routing fields disagree with the domain envelope")
    return event
