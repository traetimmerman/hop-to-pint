from collections.abc import Callable, Sequence
from dataclasses import dataclass

from hop_to_pint.domain.events import DomainEvent


@dataclass(frozen=True, slots=True)
class PublishResult:
    """Describe the publication outcome for an individual event."""

    event: DomainEvent
    success_code: str | None = None
    error_code: str | None = None
    error_message: str | None = None


def publish_batch(
    records: object,
    publish: Callable[[Sequence[DomainEvent]], tuple[PublishResult, ...]],
) -> tuple[PublishResult, ...]:
    """Validate the entire batch before submitting events for publication."""
    if not isinstance(records, list) or not records:
        raise ValueError("events must be a nonempty list")
    events = [DomainEvent.from_dict(record) for record in records]
    return publish(events)
