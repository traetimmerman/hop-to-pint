# Hop to Pint architecture

This draft describes v1 for approval in PR 0. The [project definition](project.md) owns product scope and the [implementation plan](IMPLEMENTATION_PLAN.md) owns delivery and approval gates.

## Data flow

```mermaid
flowchart LR
    Scheduler[EventBridge Scheduler] --> Ingest[Source ingest Lambdas]
    Sources[Public data APIs] --> Ingest
    Ingest --> Bus[EventBridge Custom Event Bus V2]
    Bus --> Subscriber[Subscriber]
    Subscriber --> Queue[SQS processing queue]
    Subscriber --> DeliveryDLQ[Subscriber delivery DLQ]
    Queue --> Enrich[Enrichment Lambda]
    Queue --> ProcessingDLQ[SQS processing DLQ]
    Enrich --> Table[DynamoDB]
    Table --> Read[Read Lambda]
    Read --> API[API Gateway]
```

EventBridge Scheduler invokes the ingest functions. The Custom Event Bus routes normalized events and keeps a bounded history that subscribers can read from for recovery. Standard SQS buffers consumer work. The subscriber delivery DLQ identifies failed deliveries for replay from the bus. The processing DLQ contains messages that reached SQS and exhausted consumer retries.

## Module responsibilities

- **Infrastructure** defines CDK resources, wiring, permissions, and monitoring.
- **Entry points** translate Lambda requests and SQS messages into application inputs and translate results back to their transport.
- **Application workflows** orchestrate ingestion, event processing, recomputation, and reads.
- **Domain rules** define alert validity, exposure evidence, and geographic association in terms independent of HTTP and AWS SDK types.
- **Adapters** own external API calls, EventBridge publication, and DynamoDB access. Workflows use these through application interfaces where needed.

## First data and read contracts

- Keep source facts and derived geographic evidence separate. Preserve source identifiers, source revision or observation times, and geographic granularity. State-level NASS observations supply state-level context. Annual county exposure carries its reporting period.
- Give each event a stable domain identity and revision. Record NWS alert retirement and recompute affected features when relevant crop observations change. Use alert validity for current reads and keep retirement markers for the approved replay window.
- Propose an area-filtered list and alert detail as the first client reads. Settle area semantics, ordering, page bounds, and the API representation of missing evidence before the DynamoDB ADR. Arbitrary viewport search is a later decision.
- Confirm the county dataset and vintage, NWS zone fallback, missing geometry behavior, intersection policy, and handling of Alaska and antimeridian geometries before implementing enrichment.
- Keep brewery locations and streamflow observations as context. The API exposes evidence and provenance without a composite risk score.

Record approved choices and trade-offs in this document or a linked ADR. The implementation plan lists the remaining decisions by dependent PR.
