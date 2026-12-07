# Hop to Pint

An event-driven AWS pipeline that serves location-aware evidence for hop and barley supply risk. The repository is in the planning stage.

- [Project definition](project.md) covers v1 scope and data sources.
- [Architecture draft](ARCHITECTURE.md) covers the pipeline and module boundaries.
- [Implementation plan](IMPLEMENTATION_PLAN.md) covers the PR sequence and approval gates.
- [Agent guidance](AGENTS.md) covers repository conventions and AWS skill selection.

## Maintaining AWS skills

The vendored AWS skills live in [`.agents/skills/`](.agents/skills/). [`skills-lock.json`](skills-lock.json) records the upstream repository, revision, path, and content hash for each skill.

When updating a skill, review the change against its locked upstream revision, then use the skills installer to update the selected skill from the reviewed revision. Review the vendored files and generated lockfile together. Confirm that the installed directory and declared skill name match the lock entry and that relative links from `SKILL.md` resolve. Include the vendored files and generated lockfile in the same PR. Update the agent guidance when the trigger for a pipeline skill changes.
