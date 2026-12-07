# Hop to Pint — Project Definition

## Purpose

Build an event-driven AWS application that combines public weather, crop, streamflow, and brewery data to identify and serve location-aware supply-risk signals for hop and barley regions. The first release is a data pipeline and read API; it does not place orders, contact breweries, or make operational decisions on a user's behalf.

The system must distinguish source facts from derived risk assessments. A risk response should explain which observations and geographic overlaps contributed to it, when those observations were collected, and when the result was last refreshed. V1 reports active NWS severity and crop-region overlap as explainable evidence; it does not calculate a composite score. USGS streamflow and brewery locations are context only.

## Data sources and responsibilities

| Source | Intended use | Definition needed before its ingest PR |
| --- | --- | --- |
| National Weather Service (NWS) Alerts API, GeoJSON | Ingest active weather alerts and their affected geometries, effective periods, identifiers, and update/cancellation state. | Endpoint/query scope, polling cadence, pagination, alert lifecycle and cancellation handling, source terms, and behavior for malformed or revised geometries. |
| USDA NASS Quick Stats | Retrieve the best-published hop and barley observations or progress data available for crop exposure and context. | Exact measures, statistic/category filters, geographic/time granularity, API key handling, request limits, publication cadence, and treatment of missing or revised observations. |
| USGS streamflow | Add hydrological observations as possible supply-risk context. | Exact USGS service/API and measurements, station and watershed coverage, units, observation frequency, quality flags, and method for relating stations to relevant regions. |
| Open Brewery DB | Provide brewery locations for geographic context and API response data. | Endpoint and query scope, refresh strategy, coverage and data-quality limits, terms, and handling of missing coordinates or duplicate locations. |

Each source adapter owns fetching, source-specific validation, pagination, retry/backoff, and mapping into the internal event contract. Preserve source identifiers, observation timestamps, units, and provenance. Never replace failed source calls with fabricated runtime data. Unit tests may use fixtures; integration tests must call a real source only when explicitly configured for that purpose.

Store credentials such as the USDA API key in managed secret/configuration facilities; never put credentials in source control, logs, event payloads, or CDK context. Public data remains subject to each provider's terms and availability.

## Proposed system flow

1. EventBridge Scheduler starts a separate Python ingest Lambda for each source on a source-appropriate schedule. Schedules and retry behavior remain configurable; the interval for each source is an open decision.
2. An ingest Lambda fetches and validates source data, then publishes normalized, versioned JSON events to the newer EventBridge Custom Event Bus (`AWS::EventsV2::*` resources and APIs). The bus retains events for an approved window so subscribers can resume or replay from retained history.
3. EventBridge subscribers filter event types and deliver each subscription to one purpose-specific SQS queue. Configure subscriber delivery failure handling and a DLQ, plus an SQS redrive DLQ for consumer failures. Document retry, visibility-timeout, redrive, and replay procedures. Consumers must tolerate duplicate and out-of-order delivery.
4. A geo-enrichment Lambda consumes relevant events, associates weather alert geometries with hop/barley geography and breweries in affected counties, and persists current derived results in DynamoDB. The exact spatial algorithm and DynamoDB schema are open decisions.
5. A public, read-only, throttled Lambda-backed API returns current risk features as GeoJSON. The API must expose observation time, calculation/update time, source provenance, and alert validity where available. API Gateway type, routes, filters, rate limits, and pagination remain to be defined.

## Event and processing contracts

All domain events need a documented envelope before source-specific ingestion begins. At minimum, define a stable event ID, event type, schema version, source name and source record ID, source observation/effective time, ingestion time, and a payload that retains original units and relevant geographic identifiers. Keep source facts separate from derived risk results. Version changes must be compatible or have an explicit migration/replay plan.

Initial event types to evaluate:

- `AlertIssued` and a defined update/cancellation representation for NWS alert lifecycle changes.
- `CropProgressUpdated` or another precisely named event for the selected USDA measures.
- A streamflow observation event; its name and payload depend on the selected USGS measurements.
- `BreweryAdded` or a snapshot/update event that represents the actual Open Brewery DB refresh semantics.
- A derived risk event only if downstream consumers need it; otherwise treat the DynamoDB record as the materialized current view.

Define idempotency keys from stable source identifiers and source revisions/timestamps, not from delivery attempt IDs. Specify how duplicates, stale observations, late events, source corrections, poison messages, and replayed events affect current state. A replay from a subscriber starting position must be safe and observable and must not silently downgrade newer derived data. Set retry policies explicitly rather than relying on the newer bus's shorter default delivery window.

## Geographic and risk semantics

Before implementation, document:

- The authoritative county/crop-region boundary source, boundary vintage, coordinate reference system, and normalization rules.
- Polygon intersection behavior, including boundary-touching cases and invalid geometry handling.
- How brewery points are associated with affected counties, including county boundary-touching behavior and handling of closed, planning, and non-brewery establishment types.
- How NWS alert severity and geographic overlap with crop exposure are represented as evidence, and how missing or coarser-grained crop data is disclosed. V1 has no composite score; any future score requires approved thresholds and an ADR.
- How long source observations and derived alerts remain current, and how expired or missing data is represented.
- GeoJSON coordinate order, geometry types, feature identifiers, properties, and API filtering semantics.

Do not select a geohash precision, DynamoDB key schema, GSI, or access pattern by intuition. First list expected reads and writes, including “current alerts by map viewport/area,” alert detail by ID, and any source refresh/upsert paths. Then record the chosen table/index model and its query/cost trade-offs in an ADR before defining it in CDK.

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

1. **Definition and scaffold:** reconcile `AGENTS.md`, approve the architecture and data model questions below, create a Python CDK/Python Lambda project layout and local tool configuration.
2. **Event foundation:** define versioned event schemas, the newer EventBridge Custom Event Bus and retention window, subscriber-to-queue topology, failure handling, and contract tests.
3. **Source adapters:** add one source per PR, beginning with documented API behavior, cadence, credentials, limits, and normalization tests.
4. **Geospatial enrichment:** settle boundary and distance semantics, enumerate DynamoDB access patterns, record the data model in an ADR, then implement enrichment and persistence.
5. **Read API:** settle GeoJSON and authorization contracts, then add the API, API Gateway integration, and integration tests.
6. **Operational readiness:** add alarms, runbooks, retention/recovery settings, cost estimates, and deployment guidance before production use.

Do not write infrastructure or Lambda implementation code until the plan and the initial `AGENTS.md` / `ARCHITECTURE.md` drafts are approved.

## Decisions requiring product/architecture input

Keep these unresolved until recorded in an ADR or approved project update:

1. Which USDA measures and years define the target hop/barley regions, and which boundary dataset is authoritative?
2. Which USGS measurements and geographic coverage are useful to supply risk, and how are monitoring stations associated with crop regions?
3. Which source freshness rules and evidence presentation details are required for the v1 no-score risk response?
4. Which Open Brewery DB establishment types should be displayed, and should closed or planning locations be excluded?
5. Which AWS account and Region host the initial development environment, and what data volume, API load, availability, recovery, and development cost limits are expected?
6. Which clients/consumers will use the public API, and what routes, filters, pagination, CORS, and rate limits do they need?
7. What source schedules, event bus/queue/table retention, retry windows, and replay window are required?
8. Which dependency/tool versions, CI provider, and deployment workflow fit the repository conventions and current AWS support? Python 3.15 is the selected runtime, subject to scaffold compatibility checks.

## Agent workflow

- Read `AGENTS.md` first. Use relevant project skills under `.agents/skills/` for CDK, boto3, DynamoDB, the newer EventBridge Custom Event Bus, IAM, observability, API integration, and Well-Architected review.
- Do not make an unresolved decision above on behalf of the project. Present a concise proposal and its trade-offs for approval, recording approved choices in `ARCHITECTURE.md` or an ADR.
- Start by proposing the PR plan and drafting `AGENTS.md` and `ARCHITECTURE.md` for approval. Do not implement infrastructure or Lambda code before approval.
