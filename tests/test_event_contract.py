import json
from datetime import UTC, datetime, timedelta

import pytest

from hop_to_pint.adapters.eventbridge import decode_sqs_body, publish_events
from hop_to_pint.domain.events import NWS_SOURCE, DomainEvent

OBSERVATION = datetime(2026, 11, 30, 18, tzinfo=UTC)
BUS_ARN = "fixture-bus-arn"
SCOPE = "fixture:wa"
ALERT_ID = "urn:example:nws:bulletin-2"


def alert_feature(message_type: str = "Update") -> dict[str, object]:
    return {
        "type": "Feature",
        "id": "https://example.invalid/alerts/bulletin-2",
        "geometry": None,
        "properties": {
            "id": ALERT_ID,
            "sent": "2026-11-30T17:50:00Z",
            "messageType": message_type,
            "references": [
                {
                    "identifier": "urn:example:nws:bulletin-1",
                    "sender": "sender@example.invalid",
                    "sent": "2026-11-30T17:10:00Z",
                }
            ],
            "severity": "Severe",
            "effective": "2026-11-30T17:50:00Z",
            "expires": "2026-11-30T19:50:00Z",
            "geocode": {"UGC": ["WAC077"]},
        },
    }


def alert(
    event_type: str = "nws.alert.observed",
    *,
    observed_at: datetime = OBSERVATION,
    ingested_at: datetime = OBSERVATION + timedelta(minutes=1),
    scope: str = SCOPE,
) -> DomainEvent:
    message_type = "Cancel" if event_type == "nws.alert.cancelled" else "Update"
    return DomainEvent.create(
        event_type=event_type,
        source=NWS_SOURCE,
        source_record_id=ALERT_ID,
        source_revision="revision-2",
        observed_at=observed_at,
        ingested_at=ingested_at,
        payload={"scope": scope, "feature": alert_feature(message_type)},
    )


def completed_poll(active_ids: list[str]) -> DomainEvent:
    return DomainEvent.create(
        event_type="nws.active_poll.completed",
        source=NWS_SOURCE,
        source_record_id=SCOPE,
        source_revision="poll-42",
        observed_at=OBSERVATION,
        ingested_at=OBSERVATION + timedelta(seconds=48),
        payload={"scope": SCOPE, "active_ids": active_ids},
    )


class StubClient:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.entries: list[dict[str, object]] = []
        self.bus_arn: str | None = None

    def put_events(
        self, *, EventBusArn: str, Entries: list[dict[str, object]]
    ) -> dict[str, object]:
        self.bus_arn = EventBusArn
        self.entries = Entries
        return self.response


def test_reingestion_reuses_identity_and_later_observation_is_distinct() -> None:
    event = alert()
    assert (
        alert(ingested_at=OBSERVATION + timedelta(hours=2)).event_id == event.event_id
    )
    assert alert(observed_at=OBSERVATION - timedelta(days=1)).event_id != event.event_id
    assert alert(scope="fixture:or").event_id != event.event_id
    assert alert("nws.alert.cancelled").event_id != event.event_id
    assert DomainEvent.from_dict(event.to_dict()) == event


@pytest.mark.parametrize("event_type", ["nws.alert.observed", "nws.alert.cancelled"])
def test_publishes_v2_fields_and_decodes_the_raw_sqs_body(event_type: str) -> None:
    event = alert(event_type)
    client = StubClient(
        {"Entries": [{"SuccessCode": "PUBLISHED", "EventId": "aws-id"}]}
    )
    (result,) = publish_events(client, BUS_ARN, [event])
    assert result.event == event
    assert result.success_code == "PUBLISHED"
    assert client.bus_arn == BUS_ARN
    (entry,) = client.entries
    assert entry["Time"] == OBSERVATION
    assert entry["Source"] == NWS_SOURCE
    assert entry["DetailType"] == event_type
    assert entry["SystemMetadata"] == {"DeduplicationId": event.event_id}
    detail = entry["Detail"]
    assert isinstance(detail, str)
    assert json.loads(detail) == event.to_dict()

    # RAW delivery puts the PutEvents envelope itself in the SQS body.
    body = json.dumps(
        {
            "version": "0",
            "id": "aws-assigned-id",
            "source": "hop-to-pint.nws",
            "detail-type": event_type,
            "account": "0" * 12,
            "region": "us-east-1",
            "time": "2026-11-30T18:00:00Z",
            "resources": [],
            "detail": json.loads(detail),
        }
    )
    assert decode_sqs_body(body) == event
    assert event.event_id != "aws-assigned-id"


def test_completed_poll_preserves_exact_membership_including_empty() -> None:
    for active_ids in ([], [ALERT_ID]):
        poll = completed_poll(active_ids)
        assert DomainEvent.from_dict(poll.to_dict()).payload["active_ids"] == active_ids


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("source", "another-source"),
        ("event_type", "nws.alert.unknown"),
        ("event_id", "transport-generated-id"),
        ("source_record_id", ""),
        ("source_revision", None),
        ("observed_at", "2026-11-30T18:00:00"),
        ("ingested_at", 1796061600),
        ("payload", {"scope": SCOPE}),
        ("payload", {"scope": SCOPE, "feature": alert_feature("Cancel")}),
    ],
)
def test_rejects_invalid_envelopes(field: str, value: object) -> None:
    envelope = alert().to_dict()
    envelope[field] = value
    with pytest.raises(ValueError):
        DomainEvent.from_dict(envelope)


def test_cancellation_requires_referenced_cap_message() -> None:
    feature = alert_feature("Cancel")
    properties = feature["properties"]
    assert isinstance(properties, dict)
    properties["references"] = []
    envelope = alert("nws.alert.cancelled").to_dict()
    envelope["payload"] = {"scope": SCOPE, "feature": feature}
    with pytest.raises(ValueError, match="references"):
        DomainEvent.from_dict(envelope)


@pytest.mark.parametrize("active_ids", [None, "id", [1], ["x", "x"]])
def test_rejects_ambiguous_poll_membership(active_ids: object) -> None:
    envelope = completed_poll([]).to_dict()
    envelope["payload"] = {"scope": SCOPE, "active_ids": active_ids}
    with pytest.raises(ValueError, match="active_ids"):
        DomainEvent.from_dict(envelope)


def test_rejects_routing_disagreement_and_metadata_wrapper() -> None:
    event = alert()
    body = {
        "source": NWS_SOURCE,
        "detail-type": event.event_type,
        "detail": event.to_dict(),
    }
    with pytest.raises(ValueError):
        decode_sqs_body(json.dumps({**body, "detail-type": "nws.alert.cancelled"}))
    with pytest.raises(ValueError):
        decode_sqs_body(json.dumps({"Data": body, "SystemMetadata": {}}))


def test_correlates_entry_failures_and_retries_only_the_failed_event() -> None:
    events = [alert(), alert("nws.alert.cancelled"), completed_poll([])]
    client = StubClient(
        {
            "FailedEntryCount": 1,
            "Entries": [
                {"SuccessCode": "PUBLISHED", "EventId": "aws-id"},
                {"ErrorCode": "ThrottlingException", "ErrorMessage": "slow down"},
                {"SuccessCode": "DEDUPLICATED"},
            ],
        }
    )
    results = publish_events(client, BUS_ARN, events)
    assert [r.success_code for r in results] == ["PUBLISHED", None, "DEDUPLICATED"]
    assert [(r.error_code, r.error_message) for r in results if r.error_code] == [
        ("ThrottlingException", "slow down")
    ]
    assert [r.event for r in results] == events
    client.response = {"Entries": [{"SuccessCode": "DEDUPLICATED"}]}
    (retried,) = publish_events(
        client, BUS_ARN, [r.event for r in results if r.error_code]
    )
    assert retried.event == events[1]
    assert retried.success_code == "DEDUPLICATED"
    assert len(client.entries) == 1


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"Entries": []},
        {"Entries": [{}]},
        {"Entries": [{"SuccessCode": "NEW_CODE"}]},
        {"Entries": [{"SuccessCode": "PUBLISHED", "ErrorCode": "unknown"}]},
        {"Entries": [{"SuccessCode": "PUBLISHED"}], "FailedEntryCount": 1},
    ],
)
def test_rejects_unaccountable_batch_responses(response: dict[str, object]) -> None:
    with pytest.raises(RuntimeError):
        publish_events(StubClient(response), BUS_ARN, [alert()])


@pytest.mark.parametrize("count", [0, 101])
def test_checks_entry_count_before_the_call(count: int) -> None:
    client = StubClient({})
    with pytest.raises(ValueError):
        publish_events(client, BUS_ARN, [alert()] * count)
    assert client.bus_arn is None
