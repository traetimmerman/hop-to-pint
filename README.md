# Hop to Pint

An event-driven AWS pipeline that serves location-aware evidence for hop and barley supply risk. The development foundation publishes and routes versioned NWS events.

- [Project definition](project.md) covers v1 scope and data sources.
- [Architecture](ARCHITECTURE.md) covers the pipeline and module boundaries.
- [Implementation plan](IMPLEMENTATION_PLAN.md) covers the PR sequence and approval gates.
- [Agent guidance](AGENTS.md) covers repository conventions and AWS skill selection.
- [Event contract](docs/event-contract.md) defines the first NWS events and their wire format.
- [Development EventBridge runbook](docs/development-eventbridge.md) covers alerting, the smoke test, and recovery.

## Verify locally

Install uv `0.13.13` and Node.js `24.23.0` (LTS), which includes npm. From the repository root, run the same checks that GitHub Actions runs for pull requests and pushes to `main`.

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

The default tests use local fixtures. Strict synthesis writes the Cloud Assembly to `cdk.out/` with AWS context lookups disabled. These checks run without AWS credentials.

## Maintaining AWS skills

The vendored AWS skills live in [`.agents/skills/`](.agents/skills/). [`skills-lock.json`](skills-lock.json) records the upstream repository, revision, path, and content hash for each skill.

When updating a skill, review the change against its locked upstream revision, then use the skills installer to update the selected skill from the reviewed revision. Review the vendored files and generated lockfile together. Confirm that the installed directory and declared skill name match the lock entry and that relative links from `SKILL.md` resolve. Include the vendored files and generated lockfile in the same PR. Update the agent guidance when the trigger for a pipeline skill changes.
