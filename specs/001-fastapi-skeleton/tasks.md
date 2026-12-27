---
description: "Task list for the running service skeleton (EDI-157)"
---

# Tasks: Running Service Skeleton for the AI Service

**Input**: Design documents from `specs/001-fastapi-skeleton/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/health.md](./contracts/health.md), [quickstart.md](./quickstart.md)
**Branch**: `feat/EDI-157-fastapi-skeleton`

**Tests**: MANDATORY (Constitution Principle II, NON-NEGOTIABLE). Every implementation task below names
the test that covers it. AC 7 was amended on 2026-12-27 from "exactly one test per level" to **"at
least one test per level"**, so the suite is **five tests across three levels**: two unit (T006
settings, T011 import guard), one integration (T024 port boundary), and two end-to-end (T015 health,
T028 CORS). Each defends a named requirement; none is padding.

**Organization**: Grouped by user story. Every story with an HTTP journey is independently
deliverable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: US1–US4, mapping to the spec's user stories
- Every task names its exact file path

## Path Conventions

- **Source**: `src/catalog_ai/{domain,application,infrastructure,api}`
- **Prompts**: `prompts/`
- **Tests**: `tests/{unit,integration,e2e}`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: A project that installs and whose gates run clean *before* any feature code exists, so a
later red gate means the new code and not the setup.

- [X] T001 Create the directory tree with `__init__.py` in every package: `src/catalog_ai/{domain,application,application/use_cases,infrastructure,api,api/routers}`, `tests/{unit,integration,e2e}`
- [X] T002 Write `pyproject.toml`: name `catalog-ai`, `version = "0.1.0"`, `requires-python = ">=3.12"`, hatchling build targeting `src/`, runtime dependencies `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `anthropic`, and dev dependencies `pytest`, `httpx`, `ruff`, `mypy`
- [X] T003 [P] Configure `ruff` (lint + format), `mypy` (`strict = true`) and `pytest` (`testpaths`, `pythonpath`) in `pyproject.toml`
- [X] T004 [P] Create the tracked empty prompt directory `prompts/.gitkeep` and confirm `git ls-files prompts/` lists it — satisfies AC 3
- [X] T005 Run `uv sync`, commit the resulting `uv.lock`, and confirm all four gates pass on the still-empty tree: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest`

**Checkpoint**: The project installs and every gate is green with no feature code written.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Configuration, the port contract, and the architectural guard that defends the layering
rule from the first commit onward.

**⚠️ CRITICAL**: No user story work begins until this phase completes.

- [X] T006 Write the settings unit test in `tests/unit/test_settings.py` covering settings-resolution *behaviour*: the model id defaults to `claude-sonnet-5-6` when `CATALOG_AI_MODEL` is unset and takes the environment value when set; `cors_origin_list` parses a comma-separated `CATALOG_AI_CORS_ORIGINS` (stripping whitespace, discarding empties) and yields an empty tuple when unset or empty; `provider_credential_configured` is `True` only when `ANTHROPIC_API_KEY` is set and non-empty. **Must fail before T007.**
- [X] T007 Implement `Settings` in `src/catalog_ai/infrastructure/settings.py` with `pydantic-settings`: `anthropic_api_key: SecretStr | None = None`, `model: str = "claude-sonnet-5-6"`, `cors_origins: str = ""` (a **comma-separated string, never `list[str]`** — see research R2), plus the derived `cors_origin_list` and `provider_credential_configured` properties *(tests: T006)*
- [X] T008 [P] Create `.env.example` listing `ANTHROPIC_API_KEY`, `CATALOG_AI_MODEL` and `CATALOG_AI_CORS_ORIGINS` with **placeholder values only** — satisfies AC 4 *(tests: covered by quickstart.md step 2; no automated test, as a placeholder file has no behaviour)*
- [X] T009 [P] Verify `.gitignore` already excludes `.env` (the existing `.env*` entry covers it) and that `git check-ignore .env` confirms it. Change nothing if it already passes.
- [X] T010 Define `LlmPort` as a `typing.Protocol` in `src/catalog_ai/application/ports.py` with exactly one operation, `generate_text(prompt: str) -> str`. This file MUST import nothing but `typing` *(tests: T011 enforces that import restriction; T025 proves a stand-in satisfies the protocol)*
- [X] T011 Write the **import guard** in `tests/unit/test_architecture.py`, satisfying FR-008a: walk every `.py` file under `src/catalog_ai/domain/` and `src/catalog_ai/application/`, parse it with the standard library's `ast`, collect every `Import` and `ImportFrom` node, and fail if any resolves to a forbidden **top-level** module — `fastapi`, `starlette`, `anthropic`, `httpx`, `requests`, `os`, `pathlib`. Compare on the top-level name so `fastapi.responses` is caught by `fastapi`. Also fail on imports between our own layers that point outward: `domain` may import only from `domain`, `application` only from `domain` and `application`, with relative imports resolved and checked the same way. Collect violations into a set and assert the set is empty, so a failure names the offending file and module rather than merely reporting that something is wrong. **Do not implement this by importing the layers and inspecting `sys.modules`** — that only sees what a test run happens to execute (research R6)
- [X] T012 Confirm the guard actually guards: temporarily add `import fastapi` to a file in `src/catalog_ai/application/`, run `uv run pytest tests/unit/test_architecture.py`, see it **fail and name that file**, then remove the import and see it pass. A guard never seen to fail is not known to work — this also demonstrates SC-009
- [X] T013 [P] Create `tests/fakes.py` with `RaisingLlm` (raises on any call, for proving `/health` never contacts the provider) and `StubLlm` (returns a canned string). Both satisfy `LlmPort` structurally, with no credential and no network.

**Checkpoint**: Configuration works and is unit-tested; the port contract exists; the layering rule is automatically enforced and has been *seen* to fail.

---

## Phase 3: User Story 1 — Confirm the service is running and correctly configured (P1) 🎯 MVP

**Goal**: The service starts and `GET /health` answers `200` with status, release and credential flag,
without ever contacting the provider.

**Independent Test**: Start the service from a fresh checkout and `curl http://localhost:8000/health`.
The response alone proves the process is up, identifies the build and reports configuration readiness.

### Tests for User Story 1 (MANDATORY) ⚠️

- [X] T014 [US1] Create `tests/conftest.py` with the shared fixtures the end-to-end tests need: an app factory fixture, an `httpx` client over the app, a helper for setting environment variables per test, and a helper for installing a `dependency_overrides` entry
- [X] T015 [US1] Write the end-to-end test in `tests/e2e/test_health.py`, driving `GET /health` through the HTTP stack with `httpx`: asserts `200`; asserts the body has **exactly** the three keys `status`, `version`, `anthropic_api_key_configured` and no others; asserts `version` equals the installed distribution version; asserts the flag is `False` with no key configured and `True` with one set; and overrides the model-provider dependency with `RaisingLlm` so **any** provider contact fails the test (FR-004). **Must fail before T016–T021.**

### Implementation for User Story 1

- [X] T016 [P] [US1] Create the `ServiceStatus` entity in `src/catalog_ai/domain/service_status.py` with `status: Literal["ok"]`, `release: str` (non-empty) and `provider_credential_configured: bool`. Imports `pydantic` and `typing` only — no FastAPI, no SDK, no I/O *(tests: T015; import restriction enforced by T011)*
- [X] T017 [P] [US1] Implement the release reader in `src/catalog_ai/infrastructure/version.py` using `importlib.metadata.version("catalog-ai")`. Let `PackageNotFoundError` surface rather than falling back to a placeholder string — a silent fallback defeats the single-source-of-truth decision *(tests: T015, which asserts the reported version matches the installed distribution)*
- [X] T018 [US1] Implement `get_service_status` in `src/catalog_ai/application/use_cases/get_service_status.py`, building a `ServiceStatus` from the release and the credential-presence flag. Imports `domain` and `typing` only (depends on T016) *(tests: T015; import restriction enforced by T011)*
- [X] T019 [P] [US1] Create the `HealthResponse` schema in `src/catalog_ai/api/schemas.py` — three flat fields, the entity's `release` surfacing as `version` on the wire, per [contracts/health.md](./contracts/health.md) *(tests: T015)*
- [X] T020 [US1] Implement the **single composition point** in `src/catalog_ai/api/dependencies.py`: the cached settings provider and the `LlmPort` provider. No other module may construct an adapter (Principle I, "wiring happens in one place") *(tests: T015 via its dependency override, T025)*
- [X] T021 [US1] Implement the router in `src/catalog_ai/api/routers/health.py` for `GET /health`, declaring `response_model=HealthResponse`. The handler MUST NOT depend on `LlmPort` at all *(tests: T015)*
- [X] T022 [US1] Implement `create_app()` and the module-level `app` in `src/catalog_ai/api/app.py`, mounting the health router with the interactive docs enabled *(tests: T015)*
- [X] T023 [US1] Confirm T015 now passes, start the service with `uv run uvicorn catalog_ai.api.app:app`, and confirm `/docs` lists `GET /health` — satisfies AC 10, which no automated test asserts

**Checkpoint**: The MVP. The service runs, `/health` answers correctly with and without a credential, and no provider call happens.

---

## Phase 4: User Story 2 — Exercise the service without reaching a model provider (P2)

**Goal**: The provider sits behind the port, and a stand-in substitutes for it with no change to
business-rule or use-case code.

**Independent Test**: Run `uv run pytest` with no network access and no credential configured. Everything passes and nothing reaches a provider.

### Tests for User Story 2 (MANDATORY) ⚠️

- [X] T024 [US2] Write the integration test in `tests/integration/test_generate_text.py`: the use case reaches the provider through `LlmPort`, satisfied by `StubLlm`, asserting the canned text comes back and that substitution required **no change to `application/` code** (FR-010). This is the feature's only boundary crossing. **Must fail before T025.**

### Implementation for User Story 2

- [X] T025 [US2] Implement `generate_text` in `src/catalog_ai/application/use_cases/generate_text.py`, depending on `LlmPort` only — never on the adapter, never on `anthropic` *(tests: T024; the "never on `anthropic`" half is enforced by T011)*
- [X] T026 [US2] Implement the `AnthropicLlm` adapter in `src/catalog_ai/infrastructure/anthropic_llm.py`, satisfying `LlmPort`: construct the client **lazily on first call** so import and startup need no credential; map the one operation onto a messages request against `settings.model`; extract the text from the returned content. Deliberately unexercised by the automated suite *(tests: none automated, by design — no test may call a live model; verified by hand in quickstart.md step 9)*
- [X] T027 [US2] Bind `AnthropicLlm` to the `LlmPort` provider in `src/catalog_ai/api/dependencies.py` (extends T020) *(tests: T015's override proves the seam works; T024 proves the port contract holds)*

**Checkpoint**: The whole suite passes offline with no credential. The real adapter exists and is wired.

---

## Phase 5: User Story 3 — Let the storefront reach the service during local development (P3)

**Goal**: An approved origin is permitted; an unlisted one is not; the list changes by environment
alone.

**Independent Test**: Request `/health` with an approved `Origin` and then an unlisted one, and compare the `access-control-allow-origin` response header.

### Tests for User Story 3 (MANDATORY) ⚠️

- [X] T028 [US3] Write the end-to-end test in `tests/e2e/test_cors.py`: an `Origin` on the allowed list produces a matching `access-control-allow-origin` header; an unlisted `Origin` produces **no such header**; an unset list produces no header and never `*`. **Assert on the header, never the status code** — a disallowed origin still returns `200`, because CORS is enforced by the browser, not the server (research R4). Its own file, so a CORS regression names itself in the failure output instead of appearing as "the health test broke". **Must fail before T029.**

### Implementation for User Story 3

- [X] T029 [US3] Add `CORSMiddleware` in `src/catalog_ai/api/app.py`, with `allow_origins` read from `settings.cors_origin_list`. No origin may be hardcoded, and there must be no `allow_origins=["*"]` fallback anywhere *(tests: T028)*
- [X] T030 [US3] Confirm by hand that an unset `CATALOG_AI_CORS_ORIGINS` starts the service normally and permits nothing (FR-014), and that changing the list needs only an environment change and a restart (FR-018)

**Checkpoint**: Cross-origin access matches the contract in all three configurations, proven by its own test.

---

## Phase 6: User Story 4 — Install, run and verify from the README alone (P4)

**Goal**: A fresh clone is installable, runnable and verifiable from the README with no outside help.

**Independent Test**: Clone to a new directory, follow the README verbatim, confirm each step works.

- [X] T031 [US4] Rewrite the "Local development" section of `README.md`: replace the `npm install` / `npm run dev` block with the real `uv` workflow (`uv sync`, `cp .env.example .env`, `uv run uvicorn catalog_ai.api.app:app --reload`, `uv run pytest`), and document the three environment variables and the four quality-gate commands. Write this **against what was actually built**, not from intention *(tests: T032 — no automated test can assert that prose is followable)*
- [X] T032 [US4] Verify the README on a genuinely fresh clone (`git clone . ../catalog-ai-readme-check`), following it verbatim: every command works, the service starts, the tests pass, and no npm instruction remains — satisfies AC 9

**Checkpoint**: The work is transferable to another machine or another person.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T033 [P] Security check: confirm no secret appears in source, logs, fixtures or responses, and that `.env.example` holds only placeholders. `grep -rniE "sk-ant-[a-z0-9]" --include=* .` returns only the obvious placeholder in `.env.example` and `quickstart.md`
- [X] T034 Confirm there is exactly one place declaring a version: `grep -rn "0\.1\.0" --include=*.py src/` finds nothing, and `/health` still reports the value from `pyproject.toml`
- [X] T035 Run all four quality gates and confirm green: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest`. No test skipped, disabled or weakened; no `# type: ignore` without an explanatory comment
- [X] T036 Confirm the suite is the expected five tests across three levels — `uv run pytest --collect-only -q` shows two from `tests/unit/`, one from `tests/integration/` and two from `tests/e2e/` (AC 7 as amended)
- [X] T037 Walk [quickstart.md](./quickstart.md) end to end and record the result of every step, delivering it for human sign-off (Principle V)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies — start immediately
- **Foundational (Phase 2)**: depends on Setup — **blocks every user story**
- **US1 (Phase 3)**: depends on Foundational. The MVP.
- **US2 (Phase 4)**: depends on Foundational; T027 extends T020, so it also depends on US1
- **US3 (Phase 5)**: depends on Foundational and on US1 (it needs a running app and `conftest.py` from T014), but **not** on US2
- **US4 (Phase 6)**: depends on US1–US3, since the README documents what exists
- **Polish (Phase 7)**: depends on everything

### Story independence

| Story | Independent? | Why |
|-------|--------------|-----|
| US1 | **Yes** | Fully deliverable and demonstrable alone. The genuine MVP. |
| US2 | Mostly | Its own test and use case are independent; T027 touches `dependencies.py` from T020 |
| US3 | **Yes** | Own test file, own middleware change. Needs US1's app and fixtures to exist, but no longer edits any US1 file — restored by the 2026-12-27 amendment |
| US4 | **No** | Documentation describes the finished thing, so it must come last. Unavoidable for any README task. |

### Within Each User Story

- Tests are written first and MUST fail before the implementation that satisfies them
- Domain entities → application use cases → infrastructure adapters → API routers (inward out, so the
  dependency direction follows from the order of work rather than needing to be checked afterwards —
  with T011's guard catching any slip)
- A story is complete only once the gates pass

### Parallel Opportunities

- T003 and T004 run in parallel after T002
- T008, T009 and T013 run in parallel within Foundational
- T016, T017 and T019 run in parallel within US1 (different files, no interdependency)
- Once US1 is done, US2 and US3 can proceed in parallel — they touch different files
- Little else parallelises: this is a small, mostly sequential skeleton, and claiming more parallelism than exists would just invite merge conflicts

---

## Parallel Example: User Story 1

```bash
# After T014 and T015 (the failing end-to-end test) are in place,
# these three touch different files and can proceed together:
Task: "Create ServiceStatus entity in src/catalog_ai/domain/service_status.py"
Task: "Implement the release reader in src/catalog_ai/infrastructure/version.py"
Task: "Create HealthResponse schema in src/catalog_ai/api/schemas.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 only)

1. Phase 1 Setup → the project installs and gates are green on an empty tree
2. Phase 2 Foundational → configuration unit-tested, port defined, layering guard in place and seen to fail
3. Phase 3 US1 → `/health` answers correctly, proven not to touch the provider
4. **STOP and VALIDATE**: run quickstart.md steps 1–4 and 7, hand the result to the human (Principle V)

### Incremental Delivery

1. Setup + Foundational → foundation ready, layering enforced
2. US1 → validate → the demonstrable MVP
3. US2 → the suite passes offline with the real adapter wired
4. US3 → cross-origin access matches the contract, with its own test
5. US4 → transferable to a fresh clone
6. Polish → gates, security check, full manual flow

---

## Task Summary

| Phase | Tasks | Count |
|-------|-------|-------|
| 1 — Setup | T001–T005 | 5 |
| 2 — Foundational | T006–T013 | 8 |
| 3 — US1 (P1, MVP) | T014–T023 | 10 |
| 4 — US2 (P2) | T024–T027 | 4 |
| 5 — US3 (P3) | T028–T030 | 3 |
| 6 — US4 (P4) | T031–T032 | 2 |
| 7 — Polish | T033–T037 | 5 |
| **Total** | | **37** |

**The five automated tests**: T006 (unit — settings behaviour), T011 (unit — import guard),
T024 (integration — port boundary), T015 (end-to-end — `/health` journey), T028 (end-to-end —
cross-origin headers).

---

## Notes

- `[P]` means different files and no dependency on an incomplete task
- Verify each test fails before implementing it; never skip, disable or weaken a test to make it pass
- T012 exists because a guard that has never been seen to fail is not known to work
- Commit after each task or logical group — **but not until the human approves the commit message**
  (CLAUDE.md)
- If the work needs to leave this plan, stop and explain before going on (Constitution, Development
  Workflow)
