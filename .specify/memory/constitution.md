<!--
Sync Impact Report
==================
Version change: none (template placeholders) -> 1.0.0
Bump rationale: Initial ratification. The file previously held only unfilled
  template placeholders, so there is no prior version to compare against;
  first concrete adoption is 1.0.0.

Modified principles:
  - [PRINCIPLE_1_NAME] -> I. Clean Architecture, Modular Python
  - [PRINCIPLE_2_NAME] -> II. Tests per Business Rule (NON-NEGOTIABLE)
  - [PRINCIPLE_3_NAME] -> III. Reliable AI Agents
  - [PRINCIPLE_4_NAME] -> IV. Simplicity and Type Safety
  - [PRINCIPLE_5_NAME] -> V. Human Validation Flow

Added sections:
  - Technology Defaults (was [SECTION_2_NAME])
  - Development Workflow (was [SECTION_3_NAME]), with subsections
    "Review of AI Agent Work" and "Quality Gates"

Removed sections: none

Templates requiring updates:
  - .specify/templates/plan-template.md ..... ✅ updated (Constitution Check
    gates per principle; source layout set to the layered src/ structure)
  - .specify/templates/tasks-template.md .... ✅ updated (tests are mandatory,
    not optional; layered path conventions; manual validation flow task)
  - .specify/templates/spec-template.md ..... ✅ reviewed, no change needed
    (already technology-agnostic with independently testable user stories)
  - .specify/templates/checklist-template.md ✅ reviewed, no change needed
  - .specify/templates/commands/*.md ........ n/a (directory does not exist)
  - README.md ............................... ⚠ pending (the "Local development"
    section shows `npm install` / `npm run dev`, which contradicts the Python +
    `uv` technology defaults; needs a human decision before rewriting)

Follow-up TODOs: none (no placeholders deferred)
-->

# VoxelasDuo API Constitution

## Core Principles

### I. Clean Architecture, Modular Python

- Code MUST live in a `src/` layout, one package per layer: `domain` (entities and business
  rules), `application` (use cases and ports), `infrastructure` (LLM provider, store API,
  storage) and `api` (FastAPI routers and request/response schemas).
- Dependencies MUST point inward. `domain` and `application` MUST NOT import FastAPI, SDKs or
  I/O libraries.
- External services, the LLM included, MUST be reached through ports defined as
  `typing.Protocol` in `application`, with adapters in `infrastructure`.
- Wiring happens in one place (FastAPI dependencies or a small container module). Modules
  SHOULD stay small and single-purpose.

*Rationale:* business rules stay testable without network calls, and the model, provider or
store can change without touching them.

### II. Tests per Business Rule (NON-NEGOTIABLE)

- Every business rule MUST have pytest unit tests for its expected path and its main edge and
  failure cases.
- Unit tests cover behavior, not fields. Plain Pydantic models and data mapping SHOULD NOT get
  tests of their own.
- Every use case that crosses a boundary (LLM adapter, store API, file storage) MUST have an
  integration test.
- Every user story MUST have at least one end-to-end test of its main flow, through the HTTP
  API with `httpx` (Playwright when a UI is part of the story).
- Tests SHOULD be written before or alongside the code, and MUST pass before a task is marked
  done.

*Rationale:* tests prove the rules work and keep the agent from breaking them silently,
without spending effort on code that has no logic.

### III. Reliable AI Agents

- All LLM calls MUST go through a single adapter with typed input and output. Model output
  MUST be parsed into a Pydantic model before the application uses it, and invalid output MUST
  be handled explicitly (retry once, then a clear error).
- Prompts MUST be versioned files in the repository, never strings inside business logic.
- Unit and integration tests MUST NOT call a live model. They use fakes or recorded responses.
  Evaluations against a live model run as a separate step.
- Actions with side effects outside the system (creating a product in the store, sending,
  deleting) MUST run in dry-run mode by default or require explicit confirmation.
- Every agent run MUST log its input, tool calls, output and errors with the standard
  `logging` module, with no secrets or personal data.

*Rationale:* model output is not deterministic, so the system has to check it, contain it and
make it traceable.

### IV. Simplicity and Type Safety

- Code MUST follow PEP 8, enforced by `ruff`. Public functions MUST have type hints, and
  `mypy --strict` MUST pass on `src/`.
- `Any` and `# type: ignore` are allowed only with a comment that explains why.
- Build the simplest design that meets the spec. Every new dependency MUST be justified in the
  plan and declared in `pyproject.toml`.
- Configuration and secrets come from environment variables through `pydantic-settings`.
  Secrets MUST NOT be committed or logged.

*Rationale:* less code and fewer dependencies mean less to review, and types catch errors
before tests do.

### V. Human Validation Flow

- At the end of every implementation (each completed user story or `/speckit.implement` run),
  the agent MUST deliver a manual test flow with: prerequisites, test data, numbered steps (for
  example a `curl` call or the `/docs` page), the expected result of each step, and the
  commands that run the automated tests.
- A feature is done only after the human runs this flow and confirms the result.

*Rationale:* the developer stays accountable for what ships, and every delivery can be checked
in minutes.

## Technology Defaults

- Python 3.12+, project managed with `uv` and `pyproject.toml`.
- FastAPI for the HTTP interface, Pydantic v2 for schemas and model output validation.
- pytest for unit and integration tests, `httpx` for API end-to-end tests, Playwright when
  there is a UI.
- `ruff` for linting and formatting, `mypy --strict` for type checks.
- Layout: `src/<package>/{domain,application,infrastructure,api}` and
  `tests/{unit,integration,e2e}`.
- Any change to these defaults MUST be recorded in the plan with its reason.

## Development Workflow

1. **Specify** (`/speckit.specify`): what and why, with no technology choices.
2. **Clarify** (`/speckit.clarify`): resolve open questions before planning.
3. **Plan** (`/speckit.plan`): MUST pass the Constitution Check, principle by principle.
4. **Tasks** (`/speckit.tasks`): every feature task lists the tests that go with it.
5. **Implement** (`/speckit.implement`): small steps, each ending with tests green.
6. **Validate**: the agent delivers the test flow from Principle V, and the human runs it.

### Review of AI Agent Work

- **Plan before code:** the agent MUST NOT write code until the human has reviewed the plan and
  the task list.
- **Human review:** changes come in small diffs, and the agent explains what changed and why.
- **Tests must pass:** the quality gates below MUST pass before a task is marked complete.
- The agent MUST NOT skip, disable or weaken a test to make it pass.
- If the work needs to leave the plan, the agent MUST stop and explain before going on.

### Quality Gates

- `uv run ruff check .` and `uv run ruff format --check .` pass.
- `uv run mypy src` passes.
- `uv run pytest` passes.
- No secrets in code, logs or test fixtures.
- The manual test flow has been delivered.

## Governance

- This constitution takes precedence over other practices in this project. Every plan and
  review MUST check compliance with it.
- Any exception to a principle MUST be justified in the plan's Complexity Tracking section.
- Amendments MUST state the change and its reason, and bump the version: MAJOR when a principle
  is removed or redefined, MINOR when one is added, PATCH for wording.

**Version**: 1.0.0 | **Ratified**: 2026-12-27 | **Last Amended**: 2026-12-27
