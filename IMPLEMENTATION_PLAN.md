# Hop to Pint Implementation Plan

The [project definition](project.md) sets v1 scope. The [architecture](ARCHITECTURE.md) describes the pipeline and links its decision records.

Use a focused PR for each deliverable and record the exact verification commands run. The first development milestone is an NWS alert flowing through the EventBridge Custom Event Bus, SQS, enrichment, DynamoDB, and the GeoJSON API. Add live NASS ingestion next, then brewery and streamflow context. Production deployment is outside this plan.

## Delivery sequence

### PR 0 — Architecture and repository guidance

The maintainer approved the plan, architecture and repository guidance. The first client and API scope, development smoke-test design, scaffold scope, direct dependency and toolchain pins, and CI provider are recorded in the [PR 0 decisions](PR0_DECISIONS.md).

**Acceptance** — The documents agree on v1 scope, the first end-to-end milestone, and the approval gates for scaffold, data model, and AWS deployment.

### PR 1 — Python CDK and Lambda scaffold

Create the Python CDK app, Lambda package layout, `pyproject.toml`, `uv.lock`, and CI configuration. Pin the Python 3.15 toolchain, Node.js, CDK CLI and library, and the application SDK versions. Verify the selected versions support the Lambda Event Function runtime and the EventBridge V2 resources and client. Package the locked Boto3 and Botocore versions with the publisher.

**Acceptance** — A clean checkout can sync locked dependencies and pass pytest, Ruff lint and formatting, mypy, and strict CDK synthesis in CI without AWS credentials. Document the exact commands and establish baseline CDK assertions.

### PR 2 — Event contract and EventBridge foundation

Define and version the common domain envelope with the first NWS event contract. Record how the envelope maps to `eventbridgev2.PutEvents` fields, which fields the subscriber filter matches, what arrives in the SQS message body, and how publishers handle partial entry failures. Introduce later event types alongside their adapters.

Provision the V2 bus and first standard SQS queue, subscriber, delivery role, subscriber delivery DLQ, and separate processing DLQ. Scope the delivery role to the destination and DLQ, with source account and subscriber ARN conditions. Configure subscriber retries, bus and queue retention, and subscriber failure logging and alerting. Set the recovery window based on detection and response time. Subscriber DLQ records reference events, so recover them from retained bus history. SQS processing failures use queue redrive. Establish the development account, Region, and cost limit before deployment.

**Acceptance** — CDK assertions cover IAM, filters and targets, retry and retention, and both DLQ configurations. Contract tests exercise publication, partial failure, and decoding a representative SQS message. With separate deployment approval, publish a known event in development and verify both a matching delivery and exclusion of an event that does not match.

### PR 3 — NWS Alerts ingestion

Add a scheduled adapter for `/alerts/active` with an identifying `User-Agent`, bounded retries, paginated snapshot validation, and event normalization. Decide the polling cadence, coverage, geometry fallback, and how source IDs and revision references establish lifecycle ordering. Define how to record the observation order of polls and alert revisions. Follow the [project definition](project.md#event-and-processing-contracts) for cancellation and missing-alert reconciliation. Report poll failures and age of last successful refresh.

**Acceptance** — Fixtures cover updates, cancellations observed during incomplete polls, missing or invalid geometry, complete empty snapshots, and throttling. Verify that an incomplete poll does not retire an alert based on absence. Keep the development schedule disabled until a consumer can drain its queue. Live source checks are opt-in.

### PR 4 — Geographic enrichment and DynamoDB view

Use the approved initial API reads and agree on processing writes before choosing keys or indexes. Approve an ADR covering boundary source and vintage, CRS and intersection rules, geometry dependency, data model, and rebuild strategy. Test representative large geometries and result sizes before finalizing the record shape. Define how current source facts are retained and what triggers recomputation as crop data becomes available or changes. Use deterministic identity, conditional revision checks, and retirement markers to prevent older events from restoring cancelled or superseded results. Enforce alert validity on reads and use TTL for storage cleanup.

Implement the first NWS consumer with a controlled crop fixture for verification. Configure the SQS event source mapping, partial batch failures, visibility timeout, and processing DLQ. Monitor queue age, processing failures, and DynamoDB throttling.

**Acceptance** — Tests cover invalid and boundary-touching geometries, expiry, missing crop coverage, complete-poll removal, late replay after cancellation, crop updates during an active alert, and a batch containing both successful and failed records. Verify that a delayed revision observed at or before the retiring poll's observation point cannot reactivate an alert and that a revision observed after that point can when it meets the lifecycle rules. CDK assertions cover the approved model, scoped access, event source mapping, and recovery settings.

### PR 5 — First GeoJSON API and development smoke test

Implement the approved read contract with API Gateway and a Lambda proxy integration. Prefer HTTP API unless an approved requirement calls for REST API. Return bounded, throttled, read-only GeoJSON with alert severity and validity, crop geography and granularity, provenance, observation times, and calculation time. Monitor API errors and latency.

**Acceptance** — Contract tests cover GeoJSON, bounded filters and pagination, absent or stale evidence, source validity timestamps, and exclusion of expired, retired, and cancelled alerts from current list and detail reads. With separate AWS approval, run a controlled alert and crop fixture through the deployed pipeline and verify the API response. Use isolated development state for synthetic input and clean it up after the test. Enable live NWS polling only once the consumer and monitoring are ready.

### PR 6 — USDA Quick Stats ingestion

Verify the exact hop and barley measures and filters with a query-count preflight. Respect the 50,000-record response ceiling and store the API key in managed secret configuration. Preserve units, time period, geography, source identity, and publication or revision time. Connect accepted observations to the recomputation path. Use the best published granularity and label state observations as state-level context in the API.

**Acceptance** — Tests cover count preflight, county and state observations, missing values, reporting periods, revisions, source errors, and recomputation when crop data arrives after an alert. Verify selected measures with opt-in source checks.

### PR 7 — Open Brewery DB ingestion

Use the paginated v1 endpoint and stable brewery IDs. Define refresh reconciliation, eligible establishment types, and treatment of missing coordinates. Associate eligible geocoded locations with affected counties as descriptive context.

**Acceptance** — Tests cover pagination, repeated and changed records, missing coordinates, and empty or incomplete refreshes. Successful refreshes are idempotent.

### PR 8 — USGS streamflow ingestion

Use the modern Water Data APIs. Select discharge parameters, stations, freshness and quality rules, and station-to-county association. Preserve units, observation time, location, and quality or provisional status. Streamflow remains descriptive context.

**Acceptance** — Tests cover units, stale and quality-filtered measurements, missing values, and station metadata joins. Verify any API-key requirement for expected request volume.

### PR 9 — Development operations and readiness

Exercise the recovery procedures introduced with each stage. Document deployment identity and configuration, cost, backup and rebuild procedures, notification ownership, and handoff. Distinguish Scheduler invocation failures, ingest Lambda failures, subscriber delivery failures, and SQS consumer failures.

**Acceptance** — An operator can identify stale sources, locate the failed stage, recover while events remain available, and verify that newer results survive a replay. Review `cdk diff` before any AWS change.

## Development observability

Retain development CloudWatch logs for seven days. Use built-in AWS service metrics and structured logs for routine diagnosis. Persist each source’s last successful refresh timestamp separately from the logs and retain it until a newer successful refresh replaces it. Failed or incomplete refreshes leave the timestamp unchanged. Operators use the stored timestamp to check freshness after logs expire, without a separate metric per source. Add custom metrics only when a required signal cannot be obtained from existing telemetry.

Start PR 2 with two standard-resolution alarms on the subscriber's built-in metrics. `OnFailureDestinationDelivered` signals that a delivery needs replay. `OnFailureDestinationFailed` signals that a failure could not be recorded in the delivery DLQ. Keep subscriber logging at `ERROR` and include payloads only on error. When the consumer is enabled, add alarms for processing DLQ messages and sustained queue age. Use built-in Lambda, DynamoDB and API Gateway metrics to investigate failures and latency. Add further alarms when an operator needs to take a specific action.

## Decision gates

| Before | Confirm |
| --- | --- |
| PR 1 | Approved in PR 0. See the [scaffold scope, dependencies, toolchain pins and CI provider](PR0_DECISIONS.md#approved-pr-1-scaffold). |
| PR 2 | Development account and Region, budget, retry and retention settings, bus data handling on stack deletion, alerting owner, and development deployment approval |
| PR 3 | NWS scope, freshness and lifecycle rules, geometry fallback, and source terms |
| PR 4 | Validate the model against the approved current list and detail reads, ordering and page bounds. Approve county boundaries and CRS, geometry dependencies, and the DynamoDB read/write model and recovery ADR. |
| PR 5 | Routes, response properties, CORS, throttling, and approval for the deployed smoke test |
| PRs 6–8 | Source measures or types, terms, cadence, freshness, identifiers, and revision or refresh semantics |
| PR 9 | Development availability and recovery objectives and operational handoff |

## Verification and approval

PR 0 approved the documentation and authorized PR 1 implementation. Each implementation PR runs targeted tests and the full configured suite. Report local verification and deployed smoke-test results separately. Live checks are opt-in, schedules require explicit activation, and AWS deployments require separate approval.
