# AGENTS.md

## Architecture and delivery

Read [project.md](project.md) for v1 scope, [ARCHITECTURE.md](ARCHITECTURE.md) before changing module boundaries or data flow, and [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) for the active PR and its approval gates. Use Python 3.15 with `uv` for the CDK app and Lambda code. Lambda entry points delegate to application workflows. Keep domain rules independent of HTTP and AWS SDK types and put service-specific code in adapters.

## Relevant AWS Skills

Open `.agents/skills/<name>/SKILL.md` when the task matches one of these areas.

- CDK stacks and synthesis — `aws-cdk`
- EventBridge V2 publishing, subscribers, or replay — `amazon-eventbridge-event-bus`
- Boto3 client or adapter code — `aws-sdk-python-usage`
- DynamoDB access patterns and persistence — `amazon-dynamodb`, plus `connecting-lambda-to-dynamodb` when wiring the integration
- Lambda-backed API Gateway routes — `connecting-lambda-to-api-gateway`
- Execution roles and trust policies — `aws-iam`
- AWS logs, metrics, and alarms — `aws-observability`, plus `setting-up-cloudwatch-alarm-notifications` when wiring notifications

Use [skills-lock.json](skills-lock.json) to find other vendored skills when their service is in scope. See the [README](README.md#maintaining-aws-skills) for update instructions.

## Executable Commands
PR 1 establishes the tool configuration and documents the pinned CDK CLI invocation for strict synthesis. After scaffolding, run Python commands through the project environment with `uv run`.

- **Install dependencies (locked):** `uv sync --frozen`
- **Add/remove dependency:** `uv add <package>` / `uv remove <package>`
- **Run all tests:** `uv run pytest`
- **Run single test:** `uv run pytest path/to/test_file.py::test_function_name`
- **Lint & Typecheck:** `uv run ruff check . && uv run ruff format --check . && uv run mypy .`

## Code Style & Conventions
- Use explicit Python 3.15 type annotations (`list[str]`, `X | None`) instead of implicit type conversion.
- Follow naming conventions: `snake_case` for variables/functions, `PascalCase` for classes, `UPPER_SNAKE_CASE` for constants.
- Keep functions small and focused on a single responsibility.
- **Docstring Rules:**
  - Use a single-line docstring for public functions and classes in application, domain, and adapter modules. Add `Args:` or `Returns:` sections when they clarify behavior.
  - Use descriptive names and type hints for Lambda handlers and test functions.
- **Minimal, High-Signal Inline Comments:**
  - Only write comments to explain *why* a non-obvious decision or DynamoDB constraint exists—never *what* the code does.
  - Keep inline comments brief (1 line) and never include tautological comments (e.g., `# loop through items`) or comments referencing user prompts/chat history.
  - Never leave commented-out code behind; delete unused code.

## Development & PR Conventions
- **Branch Naming & Workflow:** Always branch off an up-to-date `main` using lowercase kebab-case formatted as `<type>/<short-description>` or `<type>/<issue-id>-<short-description>` (e.g., `feat/user-profile-route`, `fix/142-empty-dynamo-query`). Allowed types: `feat`, `fix`, `refactor`, `chore`, `docs`, `test`. One branch per PR; delete branches after merge.
- **Small, focused PRs:** Scope each PR to one logical change. Do not bundle unrelated refactors or formatting passes.
- **Surgical edits:** Only modify lines required for the active task; leave adjacent code untouched.
- **Stop & plan:** If a task modifies >5 files, changes public interfaces, or alters DynamoDB access patterns, pause and confirm a brief plan first.
- **Dependency Hygiene:** Prefer Python 3.15 standard library modules over new third-party packages. When adding an approved package via `uv add`, keep version bounds explicit (e.g., `>=1.2,<2.0`) and commit the updated `uv.lock` with full package hashes.
- **PR Title Format:** Use Conventional Commits (`<type>(<scope>): <short summary>`) in the imperative mood, under 70 characters, with no trailing period (e.g., `feat(app): add user profile route`, `fix(lib): handle empty DynamoDB query`).
- **PR Description Format:** Keep descriptions scannable using four short sections:
  - **What:** 1–3 sentences summarizing the change.
  - **Why:** Context or issue reference for the change.
  - **Changes:** 3–7 concise bullet points listing the main edits.
  - **Testing:** Exact commands run to verify the change.

## Testing & Verification Rules
- Write a failing test before fixing a bug; add unit or integration tests whenever changing application logic.
- Once configured, run targeted tests during iteration, then the full pytest, Ruff lint and format, mypy, and strict CDK synthesis checks. All configured checks must pass before reporting implementation complete.
- Keep the default suite credential-free and fixture-based. Report opt-in source and deployed checks separately. Review `cdk diff` and obtain separate approval before AWS deployment.

## Boundaries & Guardrails
- **Always do:**
  - Read existing files in a module before writing new code to match local patterns.
  - Keep changes scoped strictly to the requested task.
- **Ask first:**
  - Before adding any third-party dependency—confirm the exact PyPI package name, maintenance status, and why the standard library is insufficient.
  - Before modifying DynamoDB table definitions, GSIs, key schemas, or environment configurations.
- **Never do:**
  - Never commit or push directly to `main`, and never force-push (`git push --force`) or rewrite shared history.
  - Never commit secrets, AWS credentials, or `.env` files.
  - Never install unpinned/wildcard (`*`) dependencies, unverified git URLs, or use `pip`/`uv pip` outside `pyproject.toml`.
  - Never manually edit `uv.lock`, `.venv/`, or `__pycache__/`.
  - Never delete or weaken existing tests to make a build pass.
