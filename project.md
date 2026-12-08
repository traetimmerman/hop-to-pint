# Hop to Pint — Project Definition

## Purpose

Build an event-driven AWS application that combines public weather, crop, streamflow, and brewery data to identify and serve location-aware supply-risk signals for hop and barley regions. The first release is a data pipeline and read API; it does not place orders, contact breweries, or make operational decisions on a user's behalf.

The system must distinguish source facts from derived risk assessments. A risk response should explain which observations and geographic overlaps contributed to it, when those observations were collected, and when the result was last refreshed. V1 reports active NWS severity and crop-region overlap as explainable evidence; it does not calculate a composite score. USGS streamflow and brewery locations are context only.

V1 covers all 50 U.S. states and DC. Use the best published NASS granularity available for hop and barley exposure, including annual county exposure or state-level context when county-level progress is unavailable.

## Data sources and responsibilities

| Source | Intended use | Definition needed before its ingest PR |
| --- | --- | --- |
| National Weather Service (NWS) Alerts API, GeoJSON | Ingest active weather alerts and their affected geometries, effective periods, identifiers, and update/cancellation state. | Endpoint/query scope, polling cadence, pagination, alert lifecycle and cancellation handling, source terms, and behavior for malformed or revised geometries. |
| USDA NASS Quick Stats | Retrieve the best-published hop and barley observations or progress data available for crop exposure and context. | Exact measures, statistic/category filters, geographic/time granularity, API key handling, request limits, publication cadence, and treatment of missing or revised observations. |
| USGS streamflow | Add hydrological observations as possible supply-risk context. | Exact USGS service/API and measurements, station and watershed coverage, units, observation frequency, quality flags, and method for relating stations to relevant regions. |
| Open Brewery DB | Provide brewery locations for geographic context and API response data. | Endpoint and query scope, refresh strategy, coverage and data-quality limits, terms, and handling of missing coordinates or duplicate locations. |

Each source adapter owns fetching, source-specific validation, pagination, retry/backoff, and mapping into the internal event contract. Preserve source identifiers, observation timestamps, units, and provenance. Never replace failed source calls with fabricated runtime data. Unit tests may use fixtures; integration tests must call a real source only when explicitly configured for that purpose.

Store credentials such as the USDA API key in managed secret/configuration facilities; never put credentials in source control, logs, event payloads, or CDK context. Public data remains subject to each provider's terms and availability.

## System flow

1. EventBridge Scheduler starts a separate Python ingest Lambda for each source on a source-appropriate schedule. Schedules and retry behavior remain configurable; the interval for each source is an open decision.
2. An ingest Lambda fetches and validates source data, then publishes normalized, versioned JSON events to the newer EventBridge Custom Event Bus (`AWS::EventsV2::*` resources and APIs). The bus retains events for an approved window so subscribers can resume or replay from retained history.
3. EventBridge subscribers filter event types and deliver each subscription to one purpose-specific SQS queue. Configure subscriber delivery failure handling and a DLQ, plus an SQS redrive DLQ for consumer failures. Document retry, visibility-timeout, redrive, and replay procedures. Consumers must tolerate duplicate and out-of-order delivery.
4. A geo-enrichment Lambda consumes relevant events, associates weather alert geometries with hop/barley geography and breweries in affected counties, and persists current derived results in DynamoDB. The exact spatial algorithm and DynamoDB schema are open decisions.
5. A public, read-only, throttled Lambda-backed API returns current risk features as GeoJSON. The API must expose observation time, calculation/update time, source provenance, and alert validity where available. The approved first reads are a paginated county list and alert detail. PR 5 settles API Gateway type, route spelling, CORS and rate limits.

## Event and processing contracts

All domain events need a documented envelope before source-specific ingestion begins. At minimum, define a stable event ID, event type, schema version, source name and source record ID, source observation/effective time, ingestion time, and a payload that retains original units and relevant geographic identifiers. Keep source facts separate from derived risk results. Version changes must be compatible or have an explicit migration/replay plan.

Initial event types to evaluate:

- `AlertIssued` and a defined update/cancellation representation for NWS alert lifecycle changes.
- `CropProgressUpdated` or another precisely named event for the selected USDA measures.
- A streamflow observation event; its name and payload depend on the selected USGS measurements.
- `BreweryAdded` or a snapshot/update event that represents the actual Open Brewery DB refresh semantics.
- A derived risk event only if downstream consumers need it; otherwise treat the DynamoDB record as the materialized current view.

Use stable source identifiers and source revisions or timestamps for idempotency keys. Define how duplicates, late observations, corrections, and poison messages affect current state. Keep enough revision and retirement state to prevent replay from restoring expired, superseded, or cancelled alerts. Recompute affected results when crop facts arrive or change.

The [NWS Alerts Web Service](https://www.weather.gov/documentation/services-web-alerts) documents `/alerts/active` as an index of active alerts and `/alerts` as alert history. The active query does not guarantee that cancellation records are included, so absence from it is reconciled only after a complete, successful poll of the same scope. Retire an absent alert only if its latest accepted revision was observed at or before the poll's observation point. Keep later-observed accepted revisions active subject to the normal validity and cancellation rules. Apply a valid explicit cancellation as soon as it is observed and accepted for the referenced alert under the revision rules, even if the poll is incomplete. A failed or incomplete poll never retires an alert based on absence. Alert validity still applies at read time.

Once absence retires an alert, reject reactivation by any revision observed at or before the retiring poll's observation point. A revision observed after that point may reactivate the alert if it passes the existing revision, validity, and cancellation rules.

## Geographic and risk semantics

Before implementation, document:

- The authoritative county/crop-region boundary source, boundary vintage, coordinate reference system, and normalization rules.
- Polygon intersection behavior, including boundary-touching cases and invalid geometry handling.
- How brewery points are associated with affected counties, including county boundary-touching behavior and handling of closed, planning, and non-brewery establishment types.
- How NWS alert severity and geographic overlap with crop exposure are represented as evidence, and how missing or coarser-grained crop data is disclosed. Present state-level crop observations as state-level context. Any future composite score requires approved thresholds and an ADR.
- How long source observations and derived alerts remain current, and how expired or missing data is represented.
- GeoJSON coordinate order, geometry types, feature identifiers, properties, and API filtering semantics.

Design DynamoDB keys and indexes around the [approved current county list and alert detail reads](PR0_DECISIONS.md#first-client-and-reads). Include source refresh and recomputation writes in the access patterns. Record the model and query and cost trade-offs in an ADR before defining the table in CDK.

## AWS implementation constraints

- Infrastructure is AWS CDK in Python; runtime functions use Python 3.15, after confirming the selected CDK/tool versions support it during scaffolding.
- Use separate, least-privilege execution roles for ingest, enrichment, and API functions. Scope permissions to the required bus, queues, DLQs, table, logs, tracing, and secret resources. Avoid broad wildcard grants where resource scoping is supported.
- Encrypt data at rest and in transit using AWS service defaults or an explicitly documented key decision. Do not introduce a VPC unless a documented requirement needs private networking.
- Use structured logs with correlation identifiers and no secrets. Instrument traces across ingestion, queue delivery, enrichment, persistence, and API requests where supported.
- Define operational signals and alarms for failed/stale source ingestion, EventBridge delivery failures, queue age/depth, DLQ messages, Lambda errors/throttles, DynamoDB throttling, and API errors/latency. Include runbooks for redrive and replay.
- Define environment separation, deployment account/Region, retention, backup/recovery needs, and cost expectations before production deployment.

## Quality and verification

- Test source parsing and normalization with representative fixtures, including malformed records, missing coordinates, revisions, and empty results.
- Test event validation, idempotency, duplicate/out-of-order handling, geospatial edge cases, and API GeoJSON serialization.
- Test CDK synthesis and assertions for resource wiring, encryption, DLQs, retention, tracing/logging, and IAM scope. Review `cdk diff` before any deployment.
- Keep unit tests independent of live AWS and external APIs. Make live-source checks opt-in and clearly separate them from the default test suite.
- Every PR includes a concise description and the exact verification commands run. Follow the repository's `AGENTS.md` for coding and PR conventions, updating it before implementation if its current app-oriented guidance conflicts with this project definition.

## Delivery sequence

Deliver the NWS path through EventBridge, enrichment, DynamoDB, and the GeoJSON API first. Add live NASS ingestion next, followed by brewery and streamflow context. See the [implementation plan](IMPLEMENTATION_PLAN.md) for the PR sequence, tests, and approval gates.

## Decisions requiring product/architecture input

Keep these unresolved until recorded in an ADR or approved project update:

1. Which USDA measures and years define the target hop/barley regions, and which boundary dataset is authoritative?
2. Which USGS measurements and geographic coverage are useful to supply risk, and how are monitoring stations associated with crop regions?
3. Which source freshness rules and evidence presentation details are required for the v1 no-score risk response?
4. Which Open Brewery DB establishment types should be displayed, and should closed or planning locations be excluded?
5. Which AWS account and Region host the initial development environment, and what data volume, API load, availability, recovery, and development cost limits are expected?
6. Which routes, response properties, CORS policy and rate limits will serve the county-focused map client?
7. What source schedules, event bus/queue/table retention, retry windows, and replay window are required?
8. What workflow and identity will the team use for separately approved development deployments? PR 1 verifies the [approved toolchain, dependencies and GitHub Actions configuration](PR0_DECISIONS.md#approved-pr-1-scaffold).

## Agent workflow

- Follow [AGENTS.md](AGENTS.md) for workflow and skill selection.
- Present unresolved decisions with their trade-offs for approval. Record approved choices in [ARCHITECTURE.md](ARCHITECTURE.md) or a linked ADR.
