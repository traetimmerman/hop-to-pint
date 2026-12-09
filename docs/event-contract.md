# Event contract v1

The first publisher accepts `{"events": [...]}` and returns a `results` array in request order. Each input event carries a versioned domain envelope. Each result contains its domain `event_id` and the reported `success_code`, `error_code`, and `error_message`.

| Envelope field | Meaning |
| --- | --- |
| `schema_version` | Integer `1`. A reader rejects unsupported versions. |
| `event_id` | UUIDv5 derived from source, event type, source record and revision IDs, scope, and normalized observation time. |
| `source` | `hop-to-pint.nws` for the first publisher. |
| `event_type` | One of the three NWS types below. |
| `source_record_id` | CAP message ID for an alert or canonical scope identifier for a completed poll. |
| `source_revision` | Stable source revision or poll ID. Keep it stable while retrying the same observation. |
| `observed_at` | UTC time of the source observation. A separate observation of the same revision can have a new event ID. |
| `ingested_at` | UTC time the publisher accepted the source facts. It can change on re-ingestion without changing identity. |
| `payload` | The scope and source-specific facts described below. |

Timestamps require an explicit UTC offset and are serialized in UTC. Preserve source `sent`, effective, and expiry values inside the feature. They have different meanings from observation and ingestion time.

## First NWS event types

| Type | Payload and use |
| --- | --- |
| `nws.alert.observed` | `scope` and the NWS GeoJSON `feature` for an Alert or Update. Preserve CAP identifiers and references, geometry including `null`, and source validity properties. |
| `nws.alert.cancelled` | `scope` and the Cancel feature with its nonempty CAP `references` list. The cancellation can be published when observed on an incomplete poll. |
| `nws.active_poll.completed` | `scope` and the complete, unique `active_ids` list for that scope. An empty list represents a successful complete empty poll. |

An incomplete poll produces no `nws.active_poll.completed` event. PR 3 determines polling scope and observation ordering. PR 4 reconciles missing alerts, cancellations, and replays according to the [project lifecycle rules](../project.md#event-and-processing-contracts).

## EventBridge V2 and SQS

The publisher calls `eventbridgev2.PutEvents` using the destination ARN as `EventBusArn` and supplies an ordered list of `Entries`.

| API entry field | Mapping |
| --- | --- |
| `Source` | Envelope `source` |
| `DetailType` | Envelope `event_type` |
| `Detail` | Entire envelope serialized as JSON |
| `Time` | Envelope `observed_at` |
| `SystemMetadata.DeduplicationId` | Envelope `event_id` |

The subscriber's `DATA` filter matches outer `source` and `detail-type` against the NWS source and three types above. `RAW` delivery puts the EventBridge JSON directly in each SQS `body`. The reader decodes `body.detail` and checks that its source and type agree with the outer fields. Keep consumer idempotency keyed to domain identity because SQS and replay can deliver the same event more than once. The service-generated EventBridge ID and SQS message ID identify transport attempts. [PutEvents API](https://docs.aws.amazon.com/boto3/latest/reference/services/eventbridgev2/client/put_events.html) · [Subscriber filtering](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-custom-bus-filtering.html)

## Publish failures and limits

Inspect each result even when the request succeeds. Both `PUBLISHED` and `DEDUPLICATED` are success outcomes. Retry only failed entries whose service error is transient and reuse the same event IDs. Report and correct permanent errors. A request-level exception propagates. For an ambiguous request outcome, recover with the original event IDs and account for possible duplicates during consumption.

Each batch contains one to 100 events. EventBridge rejects a request over 1 MiB before publishing any of its entries. PR 3 must size real observations and completed polls within that limit and leave room for the EventBridge envelope in SQS. Keep the current contract version in use for replay as subsequent types and versions are introduced. [EventBridge request limits](https://docs.aws.amazon.com/boto3/latest/reference/services/eventbridgev2/client/put_events.html)
