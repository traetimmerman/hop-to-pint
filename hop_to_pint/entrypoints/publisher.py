import logging
import os
from collections.abc import Sequence

from hop_to_pint.adapters.eventbridge import eventbridge_client, publish_events
from hop_to_pint.application.publisher import PublishResult, publish_batch
from hop_to_pint.domain.events import DomainEvent

LOGGER = logging.getLogger(__name__)


def handler(event: object, context: object) -> dict[str, list[dict[str, str | None]]]:
    """Publish a batch of versioned events and return individual outcomes."""
    if not isinstance(event, dict):
        raise TypeError("publisher invocation must be an object")
    results = publish_batch(event.get("events"), _publish)
    failed_ids = [result.event.event_id for result in results if result.error_code]
    if failed_ids:
        LOGGER.warning(
            "Event publication failed", extra={"failed_event_ids": failed_ids}
        )
    return {
        "results": [
            {
                "event_id": result.event.event_id,
                "success_code": result.success_code,
                "error_code": result.error_code,
                "error_message": result.error_message,
            }
            for result in results
        ]
    }


def _publish(events: Sequence[DomainEvent]) -> tuple[PublishResult, ...]:
    return publish_events(eventbridge_client(), os.environ["EVENT_BUS_ARN"], events)
