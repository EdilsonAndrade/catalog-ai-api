# Implementation Plan: Real Product Content Generation

**Branch**: `feat/EDI-159-real-product-content-endpoint` | **Date**: 2026-12-28 | **Spec**: [spec.md](spec.md)
**Spec Directory**: `specs/003-product-content-generation` | **Linear Issue**: EDI-159
**Input**: Feature specification from `specs/003-product-content-generation/spec.md`

## Summary

Implement `POST /v1/product-content` so it fulfils `contracts/product-content.md` exactly, and point
the storefront panel at it locally.

The approach, in one breath: validate the photos from their *bytes* in the domain layer; run two
calls through a new domain-shaped port on the existing Anthropic adapter — a strict tool call that
returns titles, dimensions and objections, then a streaming call that writes the description with
those titles as context; have the use case orchestrate them as an async generator of
`(event, payload)` pairs; and have the endpoint pull the **first** event before deciding its HTTP
status, so that every request-level and pre-stream provider failure is a plain JSON response and
everything after is an `error` event. Titles are cut to 60/120 characters at the last whole word by a
pure domain rule. Prompts are versioned files under `prompts/`. One new dependency,
`python-multipart`, because FastAPI cannot parse multipart form data without it.

## Technical Context

**Language/Version**: Python 3.12+ (`requires-python = ">=3.12"`), managed with `uv`
**Primary Dependencies**: FastAPI, Pydantic v2, pydantic-settings, `anthropic` 2.25.0 (`AsyncAnthropic`), uvicorn — plus **`python-multipart>=0.0.37`, new** (§ Technology Defaults)
**Storage**: None. Nothing is persisted; the storefront owns the data
**Testing**: pytest, `httpx` with `ASGITransport` for the streaming end-to-end tests; fakes for the provider; one opt-in live test
**Target Platform**: Linux/Windows server process behind the Next.js storefront; local development on Windows
**Project Type**: Web service (single HTTP API, no UI in this repository)
**Performance Goals**: First content within 10 s and the run finished within 60 s in the typical case (SC-001); hard limits 30 s to the titles and 120 s overall (FR-017)
**Constraints**: 1–5 photos, ≤ 5 MB each, JPEG/PNG/WebP by content; the stream's status line is committed before any result, so the first event has to be in hand before the response starts; no live model in unit or integration tests
**Scale/Scope**: One endpoint, one use case, two model calls, two prompt files; a single seller's run at a time, no batching

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design — both passes recorded.*

| # | Principle | Gate | Status |
|---|-----------|------|--------|
| I | Clean Architecture, Modular Python | Does the design place each piece in `domain` / `application` / `infrastructure` / `api`, with dependencies pointing inward and every external service behind a `typing.Protocol` port? | **PASS** |
| II | Tests per Business Rule (NON-NEGOTIABLE) | Does every business rule get unit tests, every boundary-crossing use case an integration test, and every user story an end-to-end test through the HTTP API? | **PASS** (with one justified split — Complexity Tracking row 2) |
| III | Reliable AI Agents | Do all LLM calls go through the single typed adapter, with versioned prompt files, Pydantic-validated output (retry once, then a clear error), no live model in tests, dry-run by default for external side effects, and logging of input/tool calls/output/errors without secrets? | **PASS** |
| IV | Simplicity and Type Safety | Is this the simplest design that meets the spec, with every new dependency justified and declared in `pyproject.toml`, full type hints, and config/secrets via `pydantic-settings`? | **PASS** |
| V | Human Validation Flow | Does the plan end with a manual test flow (prerequisites, test data, numbered steps, expected results, test commands) for the human to run? | **PASS** |

**How each gate is met**

- **I.** `domain` gains `Photo`, `DraftTitles`, `ProductFacts`, `fit_title`/`fit_titles`,
  `sniff_media_type`, `validate_photos`, `RequestRejected` and the two timeout constants — all pure,
  no I/O. `application` gains `ProductContentLlmPort` (a `typing.Protocol`) and the use case, which
  imports only `domain` and that port. `infrastructure` gains the async Anthropic methods and the
  prompt-file loader (prompt loading must live here: the import guard in
  `tests/unit/test_architecture.py` forbids `pathlib` and `os` in the two inner layers). `api` gains
  the router and the SSE encoder. Wiring stays in `api/dependencies.py` alone. The existing guard
  test enforces all of this on every run.
- **II.** Unit tests for `fit_title` (including the no-space and accented cases), `sniff_media_type`,
  `validate_photos` (each code and each `photo_index`), the dimension rules, the objection-count
  rule, the SSE encoder, and the use case's event order against `RESULT_EVENT_ORDER` with a fake
  port. Integration tests for the endpoint through `httpx` + `ASGITransport` with a fake adapter:
  happy path, 400, 413, provider failure before the first event, provider failure mid-description.
  End-to-end per user story through the HTTP API — Stories 1–4 here; Story 5's browser half is
  covered as recorded in Complexity Tracking row 2.
- **III.** Both calls go through `AnthropicLlm`, which stays the only module importing `anthropic`.
  Prompts are `prompts/product_content_facts.pt-BR.v1.md` and
  `prompts/product_content_description.pt-BR.v1.md`, versioned in the filename. The tool input is
  parsed into Pydantic domain models and read only when `stop_reason == "tool_use"`; an unreadable
  answer or an out-of-range objection count is retried exactly once and then raises `ProviderFailure`
  (FR-016, FR-023). No unit or integration test reaches the provider; the single live test is in
  `tests/live/` and skipped unless `RUN_LIVE_TESTS=1`. The feature has **no external side effect at
  all** — nothing is written, published or sent — so dry-run does not apply. Logging per run covers
  photo count and bytes, note *length*, each call and its duration, the objection count, the
  dimension source and any failure code; never the note text, the photo bytes or a credential.
- **IV.** No new abstraction beyond the one port and the pure rules; SSE, timeouts, base64 and format
  sniffing all use the standard library; `python-multipart` is the single addition and is
  unavoidable (§ Technology Defaults). Every public function is annotated and `mypy --strict` covers
  `src`. Configuration stays `Settings` via `pydantic-settings`; the two timeouts are domain
  constants, because they are the product decision in FR-017 rather than per-environment
  configuration.
- **V.** [quickstart.md](quickstart.md) — 14 numbered steps with expected results, five error cases,
  both phone and desktop viewports for the panel, and the test commands.

**Technology Defaults**: Python 3.12+, `uv`, FastAPI, Pydantic v2, pytest, `httpx`, `ruff`,
`mypy --strict` — all confirmed, none changed.

One addition to declare: **`python-multipart>=0.0.37`** in `[project.dependencies]`. FastAPI raises at
import time on a `File`/`Form` parameter without it, and the contract's request is
`multipart/form-data` by definition, so the feature cannot be delivered without it. It was absent when
planning began and was added to `pyproject.toml` and `uv.lock` during the planning session; it is now
installed (`importlib.util.find_spec("multipart")` resolves). It is the only
new dependency; `sse-starlette` and Pillow were both considered and rejected in
[research.md](research.md) §5 and §4 in favour of standard-library code.

## Project Structure

### Documentation (this feature)

```text
specs/003-product-content-generation/
├── plan.md              # This file
├── spec.md              # Feature specification (clarified)
├── research.md          # Phase 0 — 11 decisions with rationale and alternatives
├── data-model.md        # Phase 1 — what is reused, what is added
├── quickstart.md        # Phase 1 — the manual test flow (Principle V)
├── contracts/
│   ├── README.md        # Why there is no new external contract
│   └── facts-tool-schema.md   # The one new internal interface
├── checklists/
│   └── requirements.md  # Spec quality checklist — all items pass
└── tasks.md             # Phase 2 — created by /speckit.tasks, not by this command
```

### Source Code (repository root)

```text
src/catalog_ai/
├── domain/
│   └── product_content.py          # EXTENDED: Photo, DraftTitles, ProductFacts, fit_title,
│                                   #   fit_titles, sniff_media_type, validate_photos,
│                                   #   RequestRejected, FIRST_RESULT_TIMEOUT_SECONDS,
│                                   #   TOTAL_RUN_TIMEOUT_SECONDS.
│                                   #   Every existing shape is untouched.
├── application/
│   ├── errors.py                   # NEW: ProviderFailure
│   ├── ports.py                    # EXTENDED: ProductContentLlmPort (LlmPort unchanged)
│   └── use_cases/
│       └── generate_product_content.py   # NEW: the async generator of (event, payload)
├── infrastructure/
│   ├── anthropic_llm.py            # EXTENDED: AsyncAnthropic, the strict tool call, the
│   │                               #   streaming call, the Portuguese→domain mapping
│   └── prompts.py                  # NEW: loads and caches the prompt files
└── api/
    ├── dependencies.py             # EXTENDED: get_product_content_llm
    ├── sse.py                      # NEW: the four-line event encoder
    ├── app.py                      # EXTENDED: include the new router
    └── routers/
        └── product_content.py      # NEW: POST /v1/product-content

prompts/
├── product_content_facts.pt-BR.v1.md         # NEW
└── product_content_description.pt-BR.v1.md   # NEW

tests/
├── fakes.py                        # EXTENDED: a product-content fake with failure injection
├── unit/
│   ├── test_product_content_rules.py   # EXTENDED: titles, sniffing, validation, dimensions
│   ├── test_generate_product_content.py # NEW: event order and the objection retry
│   └── test_sse.py                 # NEW: the encoder against the contract's example lines
├── integration/
│   └── test_product_content_endpoint.py # NEW: happy path, 400, 413, 502 before/after
├── e2e/
│   └── test_product_content.py     # NEW: one per user story, through the HTTP API
└── live/
    └── test_product_content_live.py # NEW: skipped unless RUN_LIVE_TESTS=1
```

**Structure Decision**: The four layers and the three test directories are kept exactly as Principle
I and the Technology Defaults fix them; this feature adds files inside them and does not reshape
anything. The one addition to the layout is `tests/live/`, justified below.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| A fourth test directory, `tests/live/`, beside `unit`/`integration`/`e2e` | The issue requires one test against the real Claude API, and Principle III requires that evaluations against a live model run as a **separate step** from the suite. A directory makes "separate" structural rather than a convention someone has to remember. | Putting the live test in `integration/` with a skip marker was rejected: it would sit in the same directory as tests that are forbidden to touch the provider, so one copied decorator or one missing `skipif` turns a routine `uv run pytest` into billed API calls. A directory nobody runs by accident is the cheaper guard. |
| User Story 5's browser-level end-to-end test is not added in this repository | Principle II asks for Playwright when a UI is part of the story. Story 5's deliverable is explicitly that **the panel does not change** — its Playwright tests already exist in `../voxelasduo-app` and pass against the stand-in, which follows the same contract. Adding a second browser suite here would test the storefront's code from the wrong repository. | Writing a Playwright test here was rejected: it would need the Next.js app running, duplicate the storefront's own coverage, and still not prove more than the contract-example test plus the manual flow already do. Story 5 is covered by the frontend's existing suite, this repository's contract-example test, and quickstart steps 11–14, which cover both viewports and the failure state. |
| `ProductContentLlmPort` as a second Protocol rather than two methods on `LlmPort` | The two operations are vision + tool use + streaming and are shaped in domain terms, which is what lets the use case depend on the port alone. | Extending `LlmPort` was rejected: it would break `RaisingLlm` and `StubLlm` in `tests/fakes.py`, which implement `generate_text` alone, and would force every future text-only stand-in — `GET /health`'s above all — to implement vision and streaming it never calls. Recorded here because the issue said "the existing LLM port"; the adapter is still the same single adapter, satisfying both protocols. |

## Phase status

- **Phase 0 — research**: complete. [research.md](research.md), 11 decisions, no `NEEDS CLARIFICATION`
  left.
- **Phase 1 — design and contracts**: complete. [data-model.md](data-model.md),
  [contracts/](contracts/), [quickstart.md](quickstart.md); agent context pointer updated in
  `CLAUDE.md`.
- **Constitution re-check after Phase 1**: re-run against the finished design above — all five gates
  still PASS, with the three entries in Complexity Tracking as the only justified deviations. No gate
  changed status between the two passes.
- **Phase 2 — tasks**: not created by this command. Run `/speckit.tasks`.
