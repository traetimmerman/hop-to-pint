import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

NWS_SOURCE = "hop-to-pint.nws"
NWS_DETAIL_TYPES = (
    "nws.alert.observed",
    "nws.alert.cancelled",
    "nws.active_poll.completed",
)


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _object(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return value.astimezone(UTC)


def _timestamp(value: object, name: str) -> datetime:
    try:
        return _utc(datetime.fromisoformat(_text(value, name)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO 8601 timestamp with offset") from exc


def _timestamp_text(value: datetime) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def _validate_nws_payload(
    event_type: str, source_record_id: str, payload: dict[str, object]
) -> str:
    scope = _text(payload.get("scope"), "scope")
    if event_type == "nws.active_poll.completed":
        if scope != source_record_id:
            raise ValueError("poll source_record_id must equal its scope")
        active_ids = payload.get("active_ids")
        if not isinstance(active_ids, list):
            raise ValueError("active_ids must be an array")
        if len({_text(item, "active_ids member") for item in active_ids}) != len(
            active_ids
        ):
            raise ValueError("active_ids must be unique")
        return scope

    feature = _object(payload.get("feature"), "feature")
    if feature.get("type") != "Feature" or "geometry" not in feature:
        raise ValueError("an NWS GeoJSON Feature with a geometry member is required")
    if feature["geometry"] is not None:
        _object(feature["geometry"], "geometry")
    properties = _object(feature.get("properties"), "feature.properties")
    if properties.get("id") != source_record_id:
        raise ValueError("source_record_id must match the CAP message identifier")
    _timestamp(properties.get("sent"), "sent")
    cancelled = event_type == "nws.alert.cancelled"
    message_types = ("Cancel",) if cancelled else ("Alert", "Update")
    if properties.get("messageType") not in message_types:
        raise ValueError("NWS messageType disagrees with event_type")
    references = properties.get("references")
    if not isinstance(references, list) or (cancelled and not references):
        raise ValueError(
            "references must list the CAP messages referenced by the alert"
        )
    for item in references:
        reference = _object(item, "reference")
        _text(reference.get("identifier"), "reference.identifier")
        _text(reference.get("sender"), "reference.sender")
        _timestamp(reference.get("sent"), "reference.sent")
    return scope


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """An identified source observation and its versioned, JSON-serializable facts."""

    source: str
    event_type: str
    source_record_id: str
    source_revision: str
    observed_at: datetime
    ingested_at: datetime
    _payload_json: str = field(repr=False)
    event_id: str = field(init=False)

    def __post_init__(self) -> None:
        if self.source != NWS_SOURCE or self.event_type not in NWS_DETAIL_TYPES:
            raise ValueError("unsupported source or event_type")
        _text(self.source_record_id, "source_record_id")
        _text(self.source_revision, "source_revision")
        object.__setattr__(self, "observed_at", _utc(self.observed_at))
        object.__setattr__(self, "ingested_at", _utc(self.ingested_at))
        scope = _validate_nws_payload(
            self.event_type, self.source_record_id, self.payload
        )
        identity = [
            self.source,
            self.event_type,
            self.source_record_id,
            self.source_revision,
            scope,
            _timestamp_text(self.observed_at),
        ]
        name = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        object.__setattr__(self, "event_id", str(uuid5(NAMESPACE_URL, name)))

    @property
    def payload(self) -> dict[str, object]:
        """Return a fresh copy of the source facts."""
        return _object(json.loads(self._payload_json), "payload")

    @classmethod
    def create(
        cls,
        *,
        source: str,
        event_type: str,
        source_record_id: str,
        source_revision: str,
        observed_at: datetime,
        ingested_at: datetime,
        payload: dict[str, object],
    ) -> DomainEvent:
        """Capture a source observation with a reproducible identity."""
        try:
            encoded = json.dumps(
                payload,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain JSON values") from exc
        if json.loads(encoded) != payload:
            raise ValueError("payload must contain JSON values with string object keys")
        return cls(
            source,
            event_type,
            source_record_id,
            source_revision,
            observed_at,
            ingested_at,
            encoded,
        )

    @classmethod
    def from_dict(cls, value: object) -> DomainEvent:
        """Decode the versioned envelope and verify its domain identity."""
        envelope = _object(value, "event")
        version = envelope.get("schema_version")
        if type(version) is not int or version != 1:
            raise ValueError("unsupported schema_version")
        event = cls.create(
            source=_text(envelope.get("source"), "source"),
            event_type=_text(envelope.get("event_type"), "event_type"),
            source_record_id=_text(
                envelope.get("source_record_id"), "source_record_id"
            ),
            source_revision=_text(envelope.get("source_revision"), "source_revision"),
            observed_at=_timestamp(envelope.get("observed_at"), "observed_at"),
            ingested_at=_timestamp(envelope.get("ingested_at"), "ingested_at"),
            payload=_object(envelope.get("payload"), "payload"),
        )
        if envelope.get("event_id") != event.event_id:
            raise ValueError("event_id disagrees with the source observation identity")
        return event

    def to_dict(self) -> dict[str, object]:
        """Serialize the complete version 1 envelope for transport or storage."""
        return {
            "schema_version": 1,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "source": self.source,
            "source_record_id": self.source_record_id,
            "source_revision": self.source_revision,
            "observed_at": _timestamp_text(self.observed_at),
            "ingested_at": _timestamp_text(self.ingested_at),
            "payload": self.payload,
        }
