from datetime import UTC, datetime

import pytest

from hop_to_pint.domain.events import NWS_SOURCE, DomainEvent
from hop_to_pint.entrypoints import publisher

BUS_ARN = "fixture-bus-arn"


def _poll(revision: str) -> DomainEvent:
    at = datetime(2026, 12, 8, tzinfo=UTC)
    return DomainEvent.create(
        source=NWS_SOURCE,
        event_type="nws.active_poll.completed",
        source_record_id="fixture:wa",
        source_revision=revision,
        observed_at=at,
        ingested_at=at,
        payload={"scope": "fixture:wa", "active_ids": []},
    )


class _PublishingClient:
    def put_events(
        self, *, EventBusArn: str, Entries: list[dict[str, object]]
    ) -> dict[str, object]:
        assert EventBusArn == BUS_ARN
        assert len(Entries) == 2
        return {
            "FailedEntryCount": 1,
            "Entries": [
                {"SuccessCode": "PUBLISHED"},
                {"ErrorCode": "ThrottlingException", "ErrorMessage": "try again"},
            ],
        }


def test_handler_returns_ordered_outcomes_for_a_partial_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EVENT_BUS_ARN", BUS_ARN)
    monkeypatch.setattr(publisher, "eventbridge_client", _PublishingClient)
    first, second = _poll("first"), _poll("second")

    result = publisher.handler({"events": [first.to_dict(), second.to_dict()]}, None)

    assert result == {
        "results": [
            {
                "event_id": first.event_id,
                "success_code": "PUBLISHED",
                "error_code": None,
                "error_message": None,
            },
            {
                "event_id": second.event_id,
                "success_code": None,
                "error_code": "ThrottlingException",
                "error_message": "try again",
            },
        ]
    }


def test_handler_rejects_a_malformed_batch_before_contacting_aws(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_client() -> None:
        pytest.fail("publishing must not start before validation passes")

    monkeypatch.setattr(publisher, "eventbridge_client", unexpected_client)
    with pytest.raises(ValueError, match="schema_version"):
        publisher.handler({"events": [_poll("valid").to_dict(), {}]}, None)
