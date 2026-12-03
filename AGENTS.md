# AGENTS.md

## Tech Stack & Architecture
- **Language/Runtime:** Python 3.15 (managed via `uv`)
- **Database:** NoSQL / AWS DynamoDB (`boto3`)
- **Key Directories:**
  - `src/app/` — Route handlers and page components
  - `src/components/` — Reusable UI components
  - `src/lib/` — Shared utilities and DynamoDB clients
- **Planned boundaries:** Keep request/response handling, application orchestration, domain rules, persistence, and external AWS integrations in distinct responsibilities. Route handlers should delegate business decisions; domain rules should not depend directly on HTTP or AWS SDK details; persistence and AWS adapters should be called through the appropriate application boundary. Keep dependencies flowing inward and avoid circular dependencies. Update this description as the implementation establishes concrete module boundaries.

## Relevant AWS Skills
Use the skill matching the AWS work being done. Skills are tracked in `skills-lock.json`; do not assume every listed service is part of the deployed architecture.
- **Data and events:** `amazon-dynamodb`, `amazon-eventbridge-event-bus`, `aws-sdk-python-usage`
- **Compute and workflows:** `aws-serverless`, `aws-lambda-durable-functions`, `aws-lambda-web-functions`, `aws-step-functions`, `connecting-lambda-to-api-gateway`, `connecting-lambda-to-dynamodb`
- **Storage and networking:** `aws-storage`, `securing-s3-buckets`, `aws-networking`, `cloudfront`, `route53`, `waf`
- **Security and identity:** `aws-iam`, `aws-security`, `aws-auth`, `writing-agentcore-policy`
- **Operations and observability:** `aws-observability`, `setting-up-cloudwatch-observability`, `setting-up-cloudwatch-alarm-notifications`, `troubleshooting-application-failures`, `debugging-lambda-timeouts`, `querying-aws-cloudwatch`, `querying-aws-athena`
- **Infrastructure and cost:** `aws-cdk`, `aws-cdk-blocks`, `aws-cloudformation`, `aws-compute`, `aws-containers`, `aws-emulator`, `aws-billing-and-cost-management`, `estimating-aws-workload-costs`, `aws-well-architected-review`
- **Other AWS capabilities:** `amazon-bedrock`, `aws-lambda-managed-instances`, `aws-lambda-microvms`

## Executable Commands
Run all Python commands via `uv run` to use the project virtual environment. These are the intended commands; verify them against the project configuration as it is implemented and keep this list current:
The install and verification commands are pending until `pyproject.toml` and `uv.lock` are added; verification also requires the relevant tests and tool configuration. Once configured, use `uv run` to execute tools in the project virtual environment:
- **Install dependencies (locked):** `uv sync --frozen`
- **Add/remove dependency:** `uv add <package>` / `uv remove <package>`
- **Start dev server:** Pending; document the application startup command when an entrypoint exists, binding to loopback by default.
- **Run all tests:** `uv run pytest`
- **Run single test:** `uv run pytest path/to/test_file.py::test_function_name`
- **Lint & Typecheck:** `uv run ruff check . && uv run ruff format --check . && uv run mypy .`

## Code Style & Conventions
- Use explicit Python 3.15 type annotations (`list[str]`, `X | None`) instead of implicit type conversion.
- Reuse existing UI primitives in `src/components/` before creating new ones.
- Follow naming conventions: `snake_case` for variables/functions, `PascalCase` for classes, `UPPER_SNAKE_CASE` for constants.
- Keep functions small and focused on a single responsibility.
- **Docstring Rules:**
  - `src/lib/` & `src/components/`: Require a single-line docstring (`"""Return user profile by partition key."""`) on public functions and classes. Only add `Args:`/`Returns:` sections if behavior or types are non-obvious.
  - `src/app/` & `tests/`: Omit docstrings on route handlers and test functions; let descriptive function names and type hints speak for themselves.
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
- Once the project files, tests, and tool configuration exist, run targeted tests during iteration, then run the full `pytest`, `ruff`, and `mypy` checks before finishing.
- Once available, all lint, format, typecheck, and test commands must exit `0` before reporting a task complete.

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
