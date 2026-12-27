# Implementation Plan: Running Service Skeleton for the AI Service

**Branch**: `feat/EDI-157-fastapi-skeleton` | **Date**: 2026-12-27 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/001-fastapi-skeleton/spec.md`
**Issue**: Linear [EDI-157](https://linear.app/edilsonandrade/issue/EDI-157/backend-boilerplate-running-fastapi-skeleton-for-the-ai-service)

## Summary

Stand up a running, empty-but-complete FastAPI service in a repository that currently holds only a
README. The deliverable is structure and wiring, not behaviour: the four constitutional layers under
`src/catalog_ai/`, the three test levels under `tests/`, environment-driven settings, a single
`GET /health` endpoint reporting status + release + credential-presence, a one-method model-provider
port with a real Anthropic adapter behind it, configurable CORS, a tracked empty `prompts/`, and all
four quality gates green under `uv`.

The technical approach, settled in [research.md](./research.md): the release identifier comes from
`importlib.metadata` so `pyproject.toml` stays the single source of truth; allowed origins arrive as
one comma-separated string and are parsed in a derived property, sidestepping `pydantic-settings`'
JSON-decoding of `list` fields; `/health` resolves the credential flag from configuration alone and
is proven never to touch the provider by a stand-in that raises on contact; CORS is verified by
response-header presence rather than status code, because a disallowed origin still gets `200`; and
the Anthropic client is constructed lazily so nothing — import, startup, or any test — needs a
credential.

## Technical Context

**Language/Version**: Python 3.12+ (`requires-python = ">=3.12"`); 3.13.5 is the interpreter on this
machine and what the lockfile will be resolved against
**Primary Dependencies**: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`,
`anthropic` (runtime); `pytest`, `httpx`, `ruff`, `mypy` (development)
**Storage**: N/A — this service is stateless with respect to product data and owns no database. The
storefront owns all persistence.
**Testing**: `pytest` across `tests/{unit,integration,e2e}`; `httpx` for the end-to-end HTTP round
trip; FastAPI dependency overrides for substituting the model-provider stand-in
**Target Platform**: Linux server in deployment; Windows 11 for local development on this machine
**Project Type**: Web service (HTTP API), single project, no frontend in this repository
**Performance Goals**: None specified and none invented. `/health` does no I/O, so it is bounded by
process scheduling; setting a latency target for a skeleton with one no-I/O endpoint would be
theatre.
**Constraints**: The service MUST start and answer `/health` with no credential configured and no
network access; no automated test may reach a model provider; no secret in code, logs, fixtures or
responses; `domain` and `application` import no web framework, no SDK and no I/O library
**Scale/Scope**: One endpoint, one port with one operation, five automated tests across three levels,
four source layers. Deliberately the smallest thing that proves the wiring.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design — see below.*

| # | Principle | Gate | Status |
|---|-----------|------|--------|
| I | Clean Architecture, Modular Python | Does the design place each piece in `domain` / `application` / `infrastructure` / `api`, with dependencies pointing inward and every external service behind a `typing.Protocol` port? | **PASS** |
| II | Tests per Business Rule (NON-NEGOTIABLE) | Does every business rule get unit tests, every boundary-crossing use case an integration test, and every user story an end-to-end test through the HTTP API? | **PASS** |
| III | Reliable AI Agents | Do all LLM calls go through the single typed adapter, with versioned prompt files, Pydantic-validated output (retry once, then a clear error), no live model in tests, dry-run by default for external side effects, and logging of input/tool calls/output/errors without secrets? | **PASS, partly not-yet-applicable** — see note below |
| IV | Simplicity and Type Safety | Is this the simplest design that meets the spec, with every new dependency justified and declared in `pyproject.toml`, full type hints, and config/secrets via `pydantic-settings`? | **PASS** |
| V | Human Validation Flow | Does the plan end with a manual test flow (prerequisites, test data, numbered steps, expected results, test commands) for the human to run? | **PASS** — [quickstart.md](./quickstart.md) |

**Per-principle detail:**

- **I — PASS.** Four layers, exactly as named. `domain/` holds the status entity; `application/`
  holds the port (`typing.Protocol`) and the use case; `infrastructure/` holds the Anthropic adapter
  and the settings loader; `api/` holds the router, response schemas and the single composition
  point. Dependency direction is enforced by what each layer imports: `domain` imports only
  `pydantic`, `application` imports only `domain` and `typing`. Neither sees `fastapi`, `anthropic`
  or any I/O library — and as of the 2026-12-27 amendment this is **enforced automatically** by the
  import guard in `tests/unit/test_architecture.py` (FR-008a, research R6), not by reviewer
  attention.

- **II — PASS.** All three levels are present. The one real business rule (settings resolution) has
  a unit test; the layering rule has its own; the single boundary crossing has an integration test;
  and both user stories with an actual HTTP journey — US1 and US3 — have their own end-to-end test.
  US2 and US4 have none, for reasons set out in research R6: US2 is a property of the suite, proved
  by the suite passing offline, and US4 is documentation that only a human can confirm is
  followable. An end-to-end test for either would assert nothing. Five tests total, each defending a
  named requirement, none added for symmetry.

- **III — PASS, partly not-yet-applicable.** The applicable parts hold: there is exactly one adapter
  for all provider access, it is typed at both ends, and no test touches a live model (the suite
  uses a stand-in that raises on contact). `prompts/` is created and tracked so the versioned-prompt
  rule has its home from the first feature onward. Three parts are **not yet applicable and
  deliberately not pre-built**: Pydantic-validated output with retry-once (the port returns plain
  text by clarified decision — there is no structure to validate until a feature defines one),
  dry-run for external side effects (this feature has no side effect outside the process), and
  agent-run logging (there is no agent run to log). Building any of them now would be inventing
  structure ahead of a requirement, against Principle IV. Each attaches to the first real AI feature.

- **IV — PASS.** Five runtime dependencies, each justified: `fastapi` and `uvicorn` are the
  constitution's own defaults and there is no HTTP service without them; `pydantic` is required by
  FastAPI and by the response schema; `pydantic-settings` is mandated by Principle IV for
  configuration; `anthropic` is required by the clarified decision that the adapter genuinely calls
  the provider. Four dev dependencies, all four named by the constitution's Technology Defaults. No
  dependency is added "for later". Full type hints throughout, `mypy --strict` clean with no `Any`
  and no `type: ignore` expected.

- **V — PASS.** [quickstart.md](./quickstart.md) is the manual flow: prerequisites, test data,
  numbered steps with the exact commands, the expected result of each, and the gate commands. With
  the layering rule and the CORS behaviour now both automated, the manual flow's unique value is the
  criteria no test can assert: that the service starts from a clean state, that `/docs` lists the
  endpoint, that the README is followable on a fresh clone, and that the real adapter works against
  the live provider.

**Technology Defaults**: Python 3.12+ ✅, `uv` ✅, FastAPI ✅, Pydantic v2 ✅, pytest ✅, `httpx` ✅,
`ruff` ✅, `mypy --strict` ✅. **No deviation.** Playwright is correctly absent — this repository has
no UI.

### Post-Phase-1 re-check

Re-evaluated after writing [data-model.md](./data-model.md), [contracts/](./contracts/) and
[quickstart.md](./quickstart.md). No gate changed status. The design introduced no new dependency,
no new layer, no `Any`, and no third-party addition beyond the five runtime and four development
packages listed above.

**Re-evaluated again on 2026-12-27** after the human amended AC 7 from "exactly one test per level"
to "at least one test per level", approved the automated import guard, and approved a separate
end-to-end test for the cross-origin story. **Gate II moved from "PASS with justified deviation" to
"PASS", and Complexity Tracking is now empty** — both entries were consequences of the old test
budget, and the amendment removed their cause. The guard adds no dependency (standard-library `ast`),
so gate IV is unaffected.

## Project Structure

### Documentation (this feature)

```text
specs/001-fastapi-skeleton/
├── spec.md              # Feature specification (with Clarifications)
├── plan.md              # This file
├── research.md          # Phase 0 output — technical decisions
├── data-model.md        # Phase 1 output — entities and settings
├── quickstart.md        # Phase 1 output — the Principle V manual test flow
├── contracts/
│   └── health.md        # Phase 1 output — the GET /health contract
├── checklists/
│   └── requirements.md  # Specification quality checklist
└── tasks.md             # Phase 2 output (/speckit.tasks — not created by /speckit.plan)
```

### Source Code (repository root)

```text
pyproject.toml                        # project metadata (the single source of the version), deps, tool config
uv.lock                               # resolved lockfile, committed
.env.example                          # every variable the service reads, placeholders only
.gitignore                            # already ignores .env*  — verified, no change needed
README.md                             # rewritten: uv workflow replaces the npm instructions

src/catalog_ai/
├── __init__.py
├── domain/
│   ├── __init__.py
│   └── service_status.py             # ServiceStatus entity — no FastAPI, no SDK, no I/O
├── application/
│   ├── __init__.py
│   ├── ports.py                      # LlmPort — typing.Protocol, one operation
│   └── use_cases/
│       ├── __init__.py
│       ├── get_service_status.py     # builds ServiceStatus from release + credential presence
│       └── generate_text.py          # the use case that reaches the provider through the port
├── infrastructure/
│   ├── __init__.py
│   ├── settings.py                   # pydantic-settings; env-driven; origin parsing
│   ├── version.py                    # importlib.metadata read of the installed release
│   └── anthropic_llm.py              # AnthropicLlm adapter — lazy client, satisfies LlmPort
└── api/
    ├── __init__.py
    ├── app.py                        # create_app(): FastAPI instance, CORS middleware, router
    ├── dependencies.py               # THE composition point — settings and port providers
    ├── schemas.py                    # HealthResponse — three flat fields
    └── routers/
        ├── __init__.py
        └── health.py                 # GET /health

prompts/
└── .gitkeep                          # tracked, intentionally empty (Principle III's home)

tests/
├── __init__.py
├── conftest.py                       # shared fixtures: app factory, stand-in port, env helpers
├── fakes.py                          # RaisingLlm and StubLlm — stand-ins, no credential, no network
├── unit/
│   ├── __init__.py
│   ├── test_settings.py              # settings resolution behaviour
│   └── test_architecture.py          # import guard — ast walk over domain/ and application/
├── integration/
│   ├── __init__.py
│   └── test_generate_text.py         # use case across the port boundary
└── e2e/
    ├── __init__.py
    ├── test_health.py                # US1 — the /health journey
    └── test_cors.py                  # US3 — cross-origin headers
```

**Structure Decision**: The four-layer `src/catalog_ai/` layout and the three-way `tests/` split are
fixed by Principle I and the pre-settled package name; neither is reshaped. Three choices within that
frame are worth naming:

1. **`settings.py` and `version.py` live in `infrastructure/`, not `domain/`.** Both reach outside
   the process — one reads the environment, the other reads installed distribution metadata. Putting
   either in `domain` or `application` would be the first inward-pointing dependency violation, in
   the very feature that exists to establish the rule.
2. **`api/dependencies.py` is the single composition point** required by Principle I's "wiring
   happens in one place". It is where `AnthropicLlm` is bound to `LlmPort` and where a test
   substitutes a stand-in via `app.dependency_overrides`. No other module constructs an adapter.
3. **`tests/fakes.py` sits at the test root, not inside a level.** All three levels may need a
   stand-in, and duplicating it per level would be the kind of drift this feature exists to prevent.

## Implementation Approach

Ordered so that every step ends with something runnable and the gates green, per the constitution's
"small steps, each ending with tests green".

1. **Project skeleton and gates first.** `pyproject.toml` (name `catalog-ai`, version `0.1.0`,
   `requires-python = ">=3.12"`, hatchling build pointing at `src/`), dependency groups, `ruff` and
   `mypy --strict` configuration, `pytest` configuration. `uv sync` producing a committed `uv.lock`.
   Gates run clean on an empty tree before any feature code exists — so that a later red gate means
   the new code, not the setup.
2. **Configuration.** `infrastructure/settings.py` with the three variables, the model default, and
   the origin-parsing property. `.env.example` with placeholders only. Its unit test lands with it.
3. **The import guard, early.** `tests/unit/test_architecture.py` lands before the layers have much
   in them, so the layering rule is defended from the first commit rather than audited at the end. It
   passes trivially on a near-empty tree and starts earning its keep immediately.
4. **Status, inward out.** `domain/service_status.py`, then
   `application/use_cases/get_service_status.py`, then `infrastructure/version.py`. Each layer
   written before the one that depends on it, so the dependency direction is a consequence of the
   order of work rather than something to check afterwards — with the guard from step 3 catching any
   slip.
5. **HTTP surface.** `api/schemas.py`, `api/routers/health.py`, `api/dependencies.py`, `api/app.py`.
   The `test_health.py` end-to-end test lands here.
6. **The provider boundary.** `application/ports.py` (the `Protocol`), then
   `application/use_cases/generate_text.py`, then `infrastructure/anthropic_llm.py` with its lazy
   client. `tests/fakes.py` and the integration test land with them.
7. **Cross-origin access.** CORS middleware in `api/app.py` reading the parsed origins, with
   `test_cors.py` landing alongside it. Kept as its own step so a CORS regression names itself rather
   than surfacing as "the health test broke".
8. **`prompts/.gitkeep`**, tracked and empty.
9. **README rewritten.** The `npm install` / `npm run dev` block replaced with the real `uv`
   workflow. Written last, against what was actually built, then validated by following it — a README
   written from intention rather than from the finished thing is how AC 9 quietly fails.
10. **Full gate pass and the manual flow**, delivered as `quickstart.md`.

## Complexity Tracking

> **Empty — no outstanding violations.** Every Constitution Check gate passes without exception.

Both entries this section previously carried were consequences of AC 7's original "exactly one test
per level", and the human's amendment on 2026-12-27 removed their cause rather than merely excusing
them. Kept here as a record of what was decided and why:

| Former entry | Status | Resolution |
|--------------|--------|------------|
| **C1** — Principle II's "every user story gets an end-to-end test" not met literally; one end-to-end test covered four stories | **Resolved** | AC 7 amended to "at least one test per level". US3 now has its own end-to-end test (`tests/e2e/test_cors.py`), restoring its independence. US2 and US4 still have none, but that is a reasoned conclusion rather than a budget constraint — neither has a journey an automated test can assert (research R6). |
| **C2** — AC 2's layering rule had no automated guard | **Resolved** | Import guard added at `tests/unit/test_architecture.py`, parsing `domain/` and `application/` sources with the standard library's `ast` and failing on any forbidden import. No new dependency. FR-008a now states the requirement explicitly. |

The deliberate not-yet-applicable items under Principle III (structured-output validation, dry-run,
agent-run logging) are **not** exceptions and are not tracked here — they are requirements that
attach to the first real AI feature, as explained in the gate detail above.

## Decisions Recorded From Clarification

Carried from the spec's Clarifications session so the plan stands on its own:

| Question | Decision | Where it lands |
|----------|----------|----------------|
| Caller authentication in scope? | No — later issue; `/health` is publicly reachable | No auth middleware; FR-005 keeps the response safe to expose |
| What does the LLM port expose? | One operation: prompt in, text out | `application/ports.py` |
| Origins unset or empty? | Start normally, permit no cross-origin request | `infrastructure/settings.py`, `api/app.py` |
| Provider client library now? | Yes — installed, adapter genuinely calls it | `anthropic` in `pyproject.toml`, `infrastructure/anthropic_llm.py` |
| Status response shape? | Three flat fields | `api/schemas.py`, `contracts/health.md` |
| Automated guard for the layering rule? | Yes — AC 7 amended to "at least one test per level"; guard added | `tests/unit/test_architecture.py`, FR-008a |
| Own end-to-end test for the cross-origin story? | Yes — US3 becomes independently deliverable | `tests/e2e/test_cors.py` |

## Next Phase

`/speckit.tasks` — generate the dependency-ordered task list, each feature task naming the tests that
go with it. **No implementation until the human reviews plan and tasks and says go** (constitution,
"Plan before code").
