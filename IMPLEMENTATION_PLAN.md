# Hop to Pint Implementation Plan

## Approved direction

- **Geography:** all U.S. states and DC; associate breweries with affected counties.
- **NASS coverage:** use the best published hop/barley granularity available; allow state-level data or annual county exposure when county-level progress is unavailable.
- **Risk output:** explainable evidence only. Show active NWS severity and geographic overlap with crop exposure; do not calculate a composite score in v1.
- **Context:** USGS streamflow and brewery locations provide context, not independent risk factors or score inputs.
- **API:** public, read-only, with throttling.
- **Deployment:** one development environment first; production is later.
- **Eventing:** use the newer EventBridge Custom Event Bus, not the Classic bus.
- **Runtime:** Python 3.15 for development and Lambda, subject to confirming the selected CDK/tool versions work with it when scaffolding.

## Delivery plan

Every PR is branched from an up-to-date `main`, covers one deliverable, includes tests, and lists the exact verification commands run. Keep AWS deployment separate from synthesis and local verification; production deployment is out of scope for the first development environment.

### PR 0 — Architecture and agent guidance

Draft `ARCHITECTURE.md` and reconcile `AGENTS.md` with the pipeline rather than the repository's former app-oriented directory assumptions. Record the approved decisions above, remaining open decisions, data-flow diagram, service boundaries, and the rationale for the newer bus. Review these documents before implementation starts.

**Acceptance:** the documents agree with this plan, use Python CDK and Python Lambdas, distinguish EventBridge Scheduler from the newer Custom Event Bus, and identify decisions that still require confirmation.

### PR 1 — Python CDK and Lambda scaffold

Create a Python CDK app, Python Lambda package layout, `pyproject.toml` and `uv.lock`, test/configuration files, and local commands. Choose a supported runtime and pin versions after checking current AWS/CDK support. Keep the scaffold synthesizable without credentials or deployment.

**Acceptance:** local dependency sync, test, lint, format, type-check, and strict CDK synthesis commands are documented and pass. CDK assertions establish a baseline.

### PR 2 — Event contract and event foundation

Define the versioned JSON event envelope and initial event names for NWS alerts, NASS observations, streamflow observations, and brewery updates. Add the newer EventBridge Custom Event Bus, SQS consumer queues, processing DLQs, and one subscriber per event-type/queue target. Add subscriber delivery roles with least-privilege queue permissions and source-account/subscriber-ARN trust conditions.

- Use the Python SDK's `eventbridgev2` client and JSON `PutEvents` publishing model; do not use the Classic `events` client or Classic rules.
- Configure bus retention and subscriber retry behavior explicitly. The retention duration and retry window need a documented operational rationale before deployment.
- Configure an EventBridge subscriber delivery-failure DLQ separately from each consumer queue's SQS redrive DLQ; they capture different failure stages.
- Enable subscriber error logging before delivery is relied on. Treat publish response entry failures as errors and verify delivery at the target.
- Use subscriber starting positions for recovery/replay. Consumers remain idempotent; do not rely on bus-side deduplication as the correctness mechanism.
- Use standard SQS queues unless a later requirement establishes a need for ordered processing.

**Acceptance:** CDK assertions cover bus retention, subscriber filters and targets, retry/DLQ settings, IAM scope, and queue redrive configuration. Contract tests cover envelope validation and replay-safe idempotency behavior.

### PR 3 — NWS Alerts ingestion

Add the scheduled NWS adapter using `/alerts/active`, an identifying `User-Agent`, bounded retry/backoff, and event normalization. Model alert revisions, updates, cancellations, effective periods, source IDs, and GeoJSON geometry validation. Keep the schedule configurable and choose its cadence based on the freshness target.

**Acceptance:** fixture tests cover valid alerts, updates/cancellations, missing or invalid geometry, empty results, and throttling responses. Any live-source check is opt-in. Events reach the expected subscriber queue.

### PR 4 — USDA Quick Stats ingestion

Select the exact hop/barley measures and filters with a query-count preflight. Handle the required API key through managed secret configuration. Respect the API's 50,000-record response ceiling and preserve units, geography, year/frequency, source identifiers, and load/revision time. If county-level crop progress is unavailable, use the approved best-published-level fallback and label its granularity in stored facts and API output.

**Acceptance:** tests cover county and state records, alternate reporting frequencies, missing data, revisions, count preflight, and API errors. No measure is claimed as available until verified against Quick Stats.

### PR 5 — Open Brewery DB ingestion

Use the v1 paginated brewery endpoint, stable brewery IDs, and a refresh/upsert model. Include geocoded breweries associated with affected counties; represent missing coordinates explicitly and do not invent them. Define handling for closed, planning, and non-brewery establishment types from the API's type vocabulary.

**Acceptance:** tests cover pagination, duplicate IDs, changed records, null coordinates, and empty results. Refreshes are idempotent.

### PR 6 — USGS streamflow ingestion

Use the modern Water Data APIs, not the legacy WaterServices endpoints. Select the discharge/streamflow parameter(s), monitoring locations, observation freshness, quality rules, request cadence, and station-to-county association before coding. Preserve value, unit, location, observation time, and quality/provisional status. Streamflow remains descriptive context in v1.

**Acceptance:** tests cover units, null/quality-filtered readings, stale measurements, and station metadata joins. Live checks are opt-in; confirm any API-key need against expected request volume.

### PR 7 — Geographic enrichment and DynamoDB materialized view

Write an ADR before selecting a geometry dependency, county-boundary source/vintage, projection/normalization rules, or DynamoDB keys/indexes. Enumerate API and processing access patterns first. Associate NWS alert geometry with county exposure at the best available NASS granularity; attach brewery and USGS observations as context. Compute no composite score. Prevent late, duplicate, or replayed events from overwriting newer state.

**Acceptance:** unit tests cover polygon intersection boundaries, invalid geometries, missing source coverage, state-level fallback, idempotency, and stale-event rejection. CDK tests validate the approved table, encryption, recovery, and scoped access patterns. No data model is built before its ADR is approved.

### PR 8 — Public GeoJSON read API

Agree the route/filter/pagination contract and GeoJSON feature properties before implementation. Use API Gateway with a Lambda proxy integration; prefer HTTP API unless an approved requirement needs a REST API-only capability. Keep responses read-only, include source provenance and observation/update/validity times, and expose the evidence basis without implying a score. Configure public request throttling and bounded responses.

**Acceptance:** contract tests verify valid GeoJSON, coordinates, provenance, timestamps, source granularity, pagination, empty/stale results, and throttle-compatible errors. API integration tests use local fixtures by default.

### PR 9 — Development operations and readiness

Add operational alarms and runbooks for source freshness/errors, publish failures, subscriber delivery failures, queue age/depth, both DLQ classes, Lambda failures/throttles, DynamoDB throttling, and API errors/latency. Document local setup, environment configuration, deployment identity, stack diff/review, replay, redrive, retention, and estimated development cost.

**Acceptance:** an operator can identify a stale source, locate the failed-delivery stage, and safely recover/replay without silently replacing newer results. Verify with tests, strict synth, and `cdk diff`; deploy only after a separate explicit deployment approval.

## Remaining decisions and gates

Resolve these with an ADR or project update before the dependent PR:

1. **PR 1:** selected Python tool version, AWS Lambda runtime support, CDK versions, CI provider, deployment account and Region.
2. **PR 2:** bus retention window, subscriber retry window/attempt count, queue retention and visibility timeout, and whether development bus data is retained on stack deletion. Proposed retry behavior should account for source freshness and the required recovery window, not inherit service defaults.
3. **PR 3–6:** source-specific cadence, exact measures/parameters, source terms, and source revisions/freshness semantics.
4. **PR 5:** whether to exclude closed/planning locations and which Open Brewery DB establishment types count as a brewery for display.
5. **PR 6–7:** authoritative county boundary data/vintage, CRS, geometry library (dependency approval required), streamflow station-to-county rule, and spatial edge-case policy.
6. **PR 7:** required DynamoDB reads/writes, item retention, PITR/rebuild strategy, and cost target.
7. **PR 8:** route names, map/filter bounds, page size, public rate limits, cache policy, and CORS requirements for the actual client.
8. **PR 9:** availability target, recovery objective, alarms/notification owner, and development budget. Production environment work remains later.

## Verification baseline

Use the repository's configured `uv` commands once PR 1 establishes them: targeted tests during each implementation PR; then full pytest, Ruff check/format, mypy, and `cdk synth --strict`. Review `cdk diff` before any AWS change. External source and live AWS checks are opt-in; default unit tests use fixtures. Never report live behavior as verified by fixture tests.

## Approval boundary

This plan records the agreed implementation direction and is ready for review. PR 0 is documentation-only. Do not begin infrastructure or Lambda implementation until the initial `AGENTS.md` and `ARCHITECTURE.md` drafts have also been reviewed and approved.
