# PR 0 decisions

The first milestone is a current NWS alert, enriched with controlled crop evidence and readable through the GeoJSON API in development. The maintainer approved the v1 architecture and guidance, first-client reads, isolated smoke-test design, and PR 1 scaffold with the toolchain, dependencies and GitHub Actions checks listed below.

## Scope and consistency review

| Decision | Agreement across the repository |
| --- | --- |
| Product | V1 covers all 50 states and DC. NWS severity and crop overlap explain an alert. Annual county exposure retains its reporting period and state observations retain their granularity. Breweries and streamflow provide context. Live NASS, brewery and streamflow ingestion follow the first milestone, in that order. |
| Pipeline | Scheduled source ingestion publishes versioned events to the EventBridge V2 bus. A subscriber delivers to SQS. Enrichment consumes the queue and writes a DynamoDB view for the Lambda-backed read API. Subscriber delivery failures and consumer failures have separate DLQs and recovery paths. |
| Current state | Accepted cancellations take effect immediately. Only a complete successful same-scope poll permits retirement by absence, subject to the poll observation point. Replays obey retirement and revision ordering. Read-time validity excludes expired alerts even while their records remain stored. |
| Scaffold | PR 1 may proceed with the approved scope and pins below. Its credential-free checks cover tests, lint, formatting, type checking and strict CDK synthesis. |
| Data model | PR 4 uses the approved reads and requires approval of refresh and recomputation writes, geometry assumptions, the physical data model and the recovery ADR before defining keys or indexes. The county filter below leaves the physical schema open. |
| AWS | PR 2 requires a named development account, Region, budget, retention and recovery settings, deletion policy, alerting owner and deployment decision. Each deployment requires a reviewed diff and separate approval. Running the deployed smoke test and activating a live schedule each need explicit approval. |

The [project definition](project.md), [architecture](ARCHITECTURE.md), [implementation plan](IMPLEMENTATION_PLAN.md) and [repository guidance](AGENTS.md) set the scope and delivery gates for these decisions.

## First client and reads

The v1 reference client is a county-focused browser map. A reader selects one county or county equivalent to see current weather alerts and opens one alert to inspect the evidence. The deliverable is the API. This choice bounds the first geographic query and leaves multi-county viewport search for a later client decision.

| Approved read | Expected result |
| --- | --- |
| List current alerts for one five-digit county FIPS code | Return a GeoJSON FeatureCollection with one feature per current alert whose accepted geometry intersects the selected county under the PR 4 overlap rules. Include alerts with missing crop evidence and label that condition. A county with zero matches yields an empty collection. |
| Look up a current alert by stable alert ID | Return one GeoJSON Feature with NWS severity, validity, geographic and crop evidence, observation times, provenance and calculation time. Show county exposure and state-level context at their published granularity. An unknown, expired, cancelled or retired ID yields 404. |
| Continue a county list | Sort by source effective time descending with missing times last and stable alert ID ascending for ties. Return up to 25 features by default and allow clients to request up to 100. Scope the opaque cursor to the county and sort order. Re-evaluate validity on each request. A client paging during an upstream update can refresh from the first page to discover new matches. |

County selection makes the list predictable for a client but requires a county identifier up front. Returning alerts with unknown crop coverage lets the client distinguish missing evidence from an observed absence of exposure. PR 4 should test representative multi-county alert sizes and settle detail payload bounds before designing the DynamoDB view. PR 5 settles the route spelling, field names, browser origin policy and throttle values.

## Isolated development smoke test

Use a disposable development stack for synthetic traffic. Give each run its own bus, queues, table and API, keep live schedules disabled, and use the run ID in fixture provenance. This costs a stack deployment and teardown per run and keeps retained events, redrives and materialized rows isolated from shared development data.

1. At PR 2, after the development gates and deployment approval, publish one matching event and one otherwise valid event outside the subscriber filter. Capture event IDs, check delivery of the matching ID and check exclusion of the control over the agreed observation window.
2. At PR 5, review the stack diff, confirm the development identity and obtain approval for deployment and the test. Supply a controlled county crop observation through the PR 4 fixture path. Submit a controlled NWS alert through the normalizer and publisher with a validity window covering the run. Record the source ID, revision, county and expected overlap.
3. Poll the county list and alert detail to a bounded deadline. Verify the same alert ID, severity, validity timestamps, county crop granularity and reporting period, provenance and calculation time. Send an accepted cancellation through the publisher and verify removal from the list and a 404 on detail. On timeout, use the event ID and run ID to locate the last successful stage.
4. Capture the observed responses and delivery and consumer failure counts. Remove only this run's stack and fixture resources under the approved development deletion policy and check for retained resources. Record any outstanding cleanup alongside the result. Report credential-free test results, opt-in source checks and deployed results separately.

The PR 5 smoke test exercises the bus-to-API path with deterministic observations. A separate opt-in live-source check verifies provider access. The development NWS schedule can be activated after the consumer and monitoring are ready and the maintainer approves activation.

## Model assignments and worktree sequence

These assignments use GPT-6.2 Astra for decisions that span contracts, source semantics, or failure recovery, and GPT-6.2 Sol for implementation with a narrower contract. Reasoning effort reflects the complexity of each deliverable.

| PR | Lead model and effort | Work that can overlap |
| --- | --- | --- |
| 0. Architecture and repository guidance | `gpt-6.2-astra` high | Review client scope and smoke-test design alongside scaffold and EventBridge compatibility checks. |
| 1. Python CDK and Lambda scaffold | `gpt-6.2-sol` high | Split the scaffold and its baseline CDK assertions from CI and verification docs once the CLI and check commands are fixed. Give one owner the dependency manifests and lock. |
| 2. Event contract and EventBridge foundation | `gpt-6.2-astra` xhigh | Agree on the envelope, filter fields, and SQS payload first. Then implement the publisher and contract tests alongside CDK delivery and recovery wiring. |
| 3. NWS Alerts ingestion | `gpt-6.2-astra` high | After scope and lifecycle approval, build pagination and normalization alongside poll and revision fixture tests. Agree on observation ordering with PR 4 before implementing reconciliation. |
| 4. Geographic enrichment and DynamoDB view | `gpt-6.2-astra` xhigh | After the ADR and interface approvals, divide geometry and fixtures, lifecycle and recomputation, and persistence and SQS wiring. Verify cancellation, replay, and crop revision cases together. |
| 5. GeoJSON API and development smoke test | `gpt-6.2-sol` high | Once route and response details are approved, write response serialization and tests alongside API Gateway wiring and the fixture runner. The deployed smoke test follows integrated verification and AWS approval. |
| 6. USDA Quick Stats ingestion | `gpt-6.2-astra` high | After the NWS milestone and source decisions, develop the approved source queries and normalization alongside recomputation tests. Live preflight needs opt-in access. |
| 7. Open Brewery DB ingestion | `gpt-6.2-sol` medium | Validate source behavior independently of streamflow. After PR 6 and source approval, build the brewery adapter alongside the streamflow adapter. |
| 8. USGS streamflow ingestion | `gpt-6.2-sol` high | Validate station metadata, measurement quality, and unit handling independently of brewery work. Integrate both adapters against the agreed context interfaces. |
| 9. Development operations and readiness | `gpt-6.2-astra` high | Capture runbooks and verification steps as stages land. Perform integrated replay and recovery drills after the relevant stages and approvals are in place. |

Use one delivery branch and integration owner per PR. Put independent work in separate worktrees so agents can make progress without competing for the same files. Build the NWS path in PR order, and keep merges in dependency order. For overlapping adapter work after PR 6, coordinate writes to the shared stack and API response contract with the integration owner.

## Approved PR 1 scaffold

Build a minimal Python CDK app and Lambda package layout that keeps infrastructure, entry points, workflows, domain rules and AWS adapters in their own modules. Add a credential-free synthesis stack, baseline CDK assertions, locked publisher packaging, and a GitHub Actions workflow that runs on pull requests. Keep credentials out of CI and use the same verification commands locally and there. Pin the CI setup actions to commit SHAs and give the workflow read-only repository access.

Use CPython `3.15.2`, Node.js `24.23.0` LTS, uv `0.13.13`, and the `aws-cdk` npm CLI at `2.1149.0`. AWS supports the managed `python3.15` Event Function runtime on Amazon Linux 2023. The CPython pin is for local and CI builds. The managed runtime tracks its own patch level. Review the exact patch pins against security releases when beginning work. [CPython release](https://www.python.org/downloads/release/python-3152/) · [Lambda Event Function launch](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-lambda-python-315/) · [Node.js release](https://nodejs.org/en/blog/release/v24.23.0) · [CDK Node support](https://docs.aws.amazon.com/cdk/v2/guide/node-versions.html) · [uv release](https://github.com/astral-sh/uv/releases/tag/0.13.13) · [CDK version matrix](https://docs.aws.amazon.com/cdk/api/versions.html)

The approved direct Python packages use exact pins and a generated `uv.lock` with artifact hashes. The standard library lacks the CDK construct model, the AWS service models and SigV4 client, the project test runner, the configured formatter and linter, and static type checking.

| PyPI package | Approved version | Purpose and maintenance |
| --- | --- | --- |
| `aws-cdk-lib` | `2.278.0` | AWS-maintained construct library with Lambda `Runtime.PYTHON_3_15`, EventBridge V2 bus and subscriber types, and CDK assertions. [Release](https://pypi.org/project/aws-cdk-lib/2.278.0/) |
| `constructs` | `10.8.1` | AWS CDK project's maintained construct base class for the Python stack and its resource tree. [Release](https://pypi.org/project/constructs/10.8.1/) |
| `boto3` | `1.44.20` | AWS-maintained SDK interface used by the publisher for `eventbridgev2.PutEvents`. [Release](https://pypi.org/project/boto3/1.44.20/) |
| `botocore` | `1.44.20` | AWS-maintained service models, SigV4 signing, CBOR serialization and SDK error handling. Pin it with Boto3 so the exact EventBridge V2 model is bundled. [Release](https://pypi.org/project/botocore/1.44.20/) |
| `pytest` | `9.2.0` | Maintained by the pytest project. Runs the fixture-based application and synthesis assertions. [Release](https://pypi.org/project/pytest/9.2.0/) |
| `ruff` | `0.17.6` | Maintained by Astral. Provides the required lint and format checks. [Release](https://pypi.org/project/ruff/0.17.6/) |
| `mypy` | `2.4.1` | Maintained by the mypy project. Checks annotations and supported public interfaces. [Release](https://pypi.org/project/mypy/2.4.1/) |

AWS publishes the CDK library and CLI separately. Validate the pinned pair with strict synthesis in a clean Python 3.15 environment. Add a credential-free assertion for `python3.15` and verify the V2 subscriber's `InvokeConfiguration` in a synthesis fixture. The construct property was added in CDK `2.275.0`. [CDK Python runtime reference](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_lambda.Runtime.html?lang=python) · [EventBridge V2 subscriber target property](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_eventsv2.CfnSubscriber.InvokeConfigurationProperty.html)

The published wheel hashes matched PyPI. Inspection of `aws-cdk-lib` confirmed the Python V2 bindings and inspection of `botocore` confirmed the `PutEvents` service model. Boto3 declares `botocore>=1.44.20,<1.45.0`. Keep the SDK and its locked runtime dependencies in the Lambda artifact and keep CDK and development tools outside that artifact. [Boto3 dependency declaration](https://raw.githubusercontent.com/boto/boto3/1.44.20/setup.py) · [Lambda SDK packaging guidance](https://docs.aws.amazon.com/lambda/latest/dg/python-package.html)

PR 1 verification commands

```sh
uv python install 3.15.2
uv lock --check
uv sync --frozen
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy .
npm exec --yes --package=aws-cdk@2.1149.0 -- cdk synth --strict --no-lookups
```

The local tool check found Python `3.9.6` and Node.js `24.13.0` on `PATH`, with no `uv` executable there. PR 1 needs the pinned tools for executable verification. The version and API checks above used upstream sources. The CDK, Constructs, JSII and SDK package metadata permits 3.15, while the inspected classifiers list support through 3.14. A locked sync, actual Python 3.15 imports, Linux Lambda artifact checks and strict synthesis are PR 1 acceptance checks.

## PR 2 compatibility findings

- The SDK and CloudFormation support the Custom Event Bus, including in `us-east-1`, `us-east-2` and `us-west-2`. `PutEvents` returns an ordered result per entry, so distinguish failed entries even when the request succeeds. Use the AWS envelope's nested `detail` for the domain payload. Test subscriber filters with the actual fields and scopes the API creates and decode a representative SQS body. [Regional launch](https://aws.amazon.com/about-aws/whats-new/2026/09/eventbridge-relaunches-custom-event-buses/) · [PutEvents API](https://docs.aws.amazon.com/boto3/latest/reference/services/eventbridgev2/client/put_events.html) · [Subscriber filtering](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-custom-bus-filtering.html)
- A direct role-to-subscriber reference creates a circular CloudFormation dependency because the subscriber requires the role ARN. Use the chosen subscriber name and a wildcard for its generated ARN suffix, scoped to the development account and Region. Verify the resulting trust policy during the approved delivery test. [Subscriber authorization](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-custom-bus-access-actions.html) · [CloudFormation subscriber definition](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-eventsv2-subscriber.html)
