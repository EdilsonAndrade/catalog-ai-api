# Implementation Plan: Product Image Generation

**Branch**: `feat/EDI-160-product-image-generation` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/004-product-image-generation/spec.md`
**Linear Issue**: EDI-160

> **Branch note**: Spec Kit's scripts expect a `NNN-name` branch. This project's `CLAUDE.md` fixes the
> naming as `feat/<issue-id>-short-title`, and project rules come first, so the branch is
> `feat/EDI-160-product-image-generation` and the Spec Kit scripts are run with
> `SPECIFY_FEATURE=004-product-image-generation`. The spec directory numbering is unaffected.

## Summary

The service gains the ability to produce photographs. A run already takes one to five photos and a
note and streams five text results; it will now also accept a request for images, generate three (up
to nine) square 1200×1200 JPEGs under 1 MB in which the **real product is unchanged and only its
surroundings differ**, add a measurement image when — and only when — a size was genuinely established,
and stream each image inline as its own event. The seller picks which to keep in the panel and applies
them to the product in one click; the storefront, which owns storage, uploads only the selected ones.

Technically this is a **second provider behind a third port**. Gemini 2.5 Flash Image
(`gemini-2.5-flash-image`, about 4 cents an image) does the reference-driven editing; the existing
Anthropic adapter keeps all of the text, untouched. Pillow normalises every returned image to the exact
shape, format and byte ceiling the contract will promise, and draws the measurement figures
deterministically so the numbers on a listing can never be a model's hallucination. Images are
generated concurrently under a bounded semaphore to fit the time budget, each with one retry, and
whatever succeeded is delivered even when some did not.

## Technical Context

**Language/Version**: Python 3.12+ (unchanged)
**Primary Dependencies**: FastAPI, Pydantic v2, pydantic-settings, `anthropic` (text, unchanged) —
**new**: `google-genai` (image provider), `Pillow` (normalisation and the measurement overlay)
**Storage**: none in this service. It holds no image and keeps no copy after a run (FR-006). The
storefront owns storage and writes to Vercel Blob only when the seller applies.
**Testing**: pytest, `httpx` for the HTTP end-to-end tests, Playwright in the storefront repo for the
panel. No live model in unit or integration tests; live checks stay under `tests/live/`.
**Target Platform**: Linux server (the service) and the Next.js storefront admin, phone and desktop
**Project Type**: web service (AI) + a panel in a separate Next.js repository
**Performance Goals**: titles still within 30 s and the text run within 120 s, unchanged and independent
of images; each image within 60 s; the image part within 45 s + 40 s per image requested
**Constraints**: every delivered image square, ~1200×1200, JPEG, **≤ 1 MB** (a hard limit, not a target);
the product's colour, shape, structure and proportions unchanged; no measurement shown that was not
established; no image stored
**Scale/Scope**: one seller at a time, at most ten images a run (nine scene + one measurement), roughly
12–35 cents a run

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design — see the second status column.*

| # | Principle | Gate | Pre-design | Post-design |
|---|-----------|------|-----------|------------|
| I | Clean Architecture, Modular Python | Does the design place each piece in `domain` / `application` / `infrastructure` / `api`, with dependencies pointing inward and every external service behind a `typing.Protocol` port? | **PASS** | **PASS** |
| II | Tests per Business Rule (NON-NEGOTIABLE) | Does every business rule get unit tests, every boundary-crossing use case an integration test, and every user story an end-to-end test through the HTTP API? | **PASS** | **PASS** |
| III | Reliable AI Agents | Do all LLM calls go through the single typed adapter, with versioned prompt files, Pydantic-validated output (retry once, then a clear error), no live model in tests, dry-run by default for external side effects, and logging of input/tool calls/output/errors without secrets? | **PASS** | **PASS** |
| IV | Simplicity and Type Safety | Is this the simplest design that meets the spec, with every new dependency justified and declared in `pyproject.toml`, full type hints, and config/secrets via `pydantic-settings`? | **PASS** | **PASS** |
| V | Human Validation Flow | Does the plan end with a manual test flow (prerequisites, test data, numbered steps, expected results, test commands) for the human to run? | **PASS** | **PASS** |

**How each gate is met**

- **I** — The new rules (how many images are allowed, what the overlay states, how an image is
  normalised in principle) are pure functions and models in `domain/product_image.py`, importing
  nothing but Pydantic and the standard library. The orchestration sits in
  `application/use_cases/generate_product_images.py` behind a new `ProductImageLlmPort`
  (`typing.Protocol`) in `application/ports.py`. Gemini and Pillow are reached only from
  `infrastructure/`. The API layer adds event rendering and request fields and no logic.
  `tests/unit/test_architecture.py` already guards the import directions and is extended to cover the
  new modules, so a violation fails the suite rather than a review.
- **II** — Every FR with a decision in it gets a unit test (the counts, the overlay figures, the
  normalisation ladder, the switch logic, the partial-set reporting). The new use case gets integration
  tests against a fake port. Each of the six user stories gets an end-to-end test through
  `POST /v1/product-content` with `httpx`. The panel's stories get Playwright tests in the storefront
  repo, as Principle II requires when a UI is part of the story.
- **III** — The image provider is reached through exactly one adapter. Its instruction lives in a
  versioned prompt file under `prompts/` (`product_image_scene.pt-BR.v1.md`,
  `product_image_measure.pt-BR.v1.md`), never a string in logic. The provider's answer is validated
  into a Pydantic model before use, and an image that fails to decode is a provider failure, not a
  crash. Each image retries exactly once, then reports a clear error. No unit or integration test calls
  a live model; `tests/live/` holds the live checks. Every run logs its inputs, the model used, the
  per-image outcome and its errors — the note's *length* and never its text, no credential, no image
  bytes.
- **IV** — Two new dependencies, both justified in `research.md` §1 and §3 and declared in
  `pyproject.toml`: `google-genai` because Claude cannot produce images, and `Pillow` because a hard
  1 MB ceiling and an exact 1200×1200 square cannot be guaranteed by asking a provider nicely. Both
  earn their place twice over — Pillow also draws the measurement figures, which is what makes them
  testable. Everything is typed; `mypy --strict` and `ruff` stay clean. The three new settings go
  through the existing `pydantic-settings` model, and the image counts stay domain constants because
  they are product decisions, not per-environment configuration.
- **V** — `quickstart.md` carries the manual flow, and it is repeated in the final report as
  `CLAUDE.md` requires.

**Technology Defaults**: Python 3.12+, `uv`, FastAPI, Pydantic v2, pytest, `httpx`, `ruff`,
`mypy --strict` — all confirmed, no deviation. Playwright is used in the storefront repo, as the
constitution's testing defaults allow for a UI.

**Contract**: `contracts/product-content.md` is the authority and gains a **version 1.1** section
describing the image request fields and the image events. None of the five text results changes in
name, shape or order, and a receiver that ignores the additions keeps working (FR-005, FR-007). The
contract-example test is extended to parse the new examples, so the prose and the models cannot drift.

## Project Structure

### Documentation (this feature)

```text
specs/004-product-image-generation/
├── spec.md               # What and why (done)
├── plan.md               # This file
├── research.md           # Phase 0: every technology choice, with rejections (done)
├── data-model.md         # Phase 1: the new shapes and their rules
├── quickstart.md         # Phase 1: the manual validation flow
├── contracts/
│   └── product-content-v1.1.md   # The addition, to be merged into the root contract
├── checklists/
│   └── requirements.md   # Spec quality checklist (passing)
└── tasks.md              # Phase 2, written by /speckit.tasks
```

### Source Code (repository root)

```text
src/catalog_ai/
├── domain/
│   ├── product_content.py        # EXTENDED: image event names, ordering, error codes
│   └── product_image.py          # NEW: image shapes, counts, overlay rules, normalisation rules
├── application/
│   ├── ports.py                  # EXTENDED: ProductImageLlmPort (typing.Protocol)
│   └── use_cases/
│       ├── generate_product_content.py   # EXTENDED: honour the switches, splice in images
│       └── generate_product_images.py    # NEW: concurrency, retry, partial delivery
├── infrastructure/
│   ├── settings.py               # EXTENDED: GEMINI_API_KEY, CATALOG_AI_IMAGE_MODEL, concurrency
│   ├── prompts.py                # EXTENDED: load the two new prompt files
│   ├── gemini_images.py          # NEW: the only module that imports google-genai
│   └── image_pipeline.py         # NEW: the only module that imports Pillow
└── api/
    ├── routers/product_content.py  # EXTENDED: the new request fields
    ├── schemas.py                  # EXTENDED: request parsing for the switches and the count
    └── sse.py                      # unchanged; the new events render through it

prompts/
├── product_content_facts.pt-BR.v1.md      # unchanged
├── product_content_description.pt-BR.v1.md # unchanged
├── product_image_scene.pt-BR.v1.md         # NEW
└── product_image_measure.pt-BR.v1.md       # NEW

contracts/product-content.md        # EXTENDED to version 1.1

tests/
├── unit/        # counts, overlay figures, normalisation, switches, architecture guard
├── integration/ # the new use case and the Gemini adapter, against fakes
├── e2e/         # one per user story, through the HTTP API with httpx
└── live/        # the live image check, excluded from the default run
```

**Structure Decision**: the existing four-layer layout is kept exactly as it is. This feature adds two
infrastructure modules (one per external dependency, so each dependency has exactly one import site),
one domain module, one use case and one port. Nothing is reshaped, and no new top-level directory
appears.

### Storefront (`../voxelasduo-app`)

```text
components/admin/PainelConteudoIA.tsx     # EXTENDED: the three switches, the count, the gallery
lib/conteudoProduto/
├── tipos.ts                 # EXTENDED: the image event types
├── sse.ts / cliente.ts      # EXTENDED: read the new events
├── clienteFalso.ts          # EXTENDED: fake images, so the panel still demos offline
├── aplicarAoFormulario.ts   # EXTENDED: apply selected images alongside the text
└── selecaoImagens.ts        # NEW: the selection rule (all on, never empty)
```

The storefront keeps owning storage: on apply it posts the selected images to its existing
`/api/produtos/upload` route, which writes to Vercel Blob, and appends the returned URLs to the
product's `fotos` array, leaving the existing photographs and their order alone (FR-035).

## Implementation Phases

**Phase A — Foundation (no behaviour change)**: the new settings, the two new prompt files, the domain
module with its constants and rules, the port, and the extension of the architecture guard. Everything
testable without a provider.

**Phase B — The images (US1)**: the Gemini adapter, the Pillow pipeline, the use case with its
concurrency and retry, the new events, and the contract's version 1.1. End of this phase: a request
asking for images gets three faithful square JPEGs.

**Phase C — The switches (US2)**: independent parts in the request and the use case, including the
refusal when nothing at all is asked for.

**Phase D — The panel and apply (US3)**: the switches, the gallery, the never-empty selection and the
upload-on-apply in the storefront.

**Phase E — Count and measurement (US4, US5)**: the three-to-nine choice with its refusal and the
six-photo warning, then the measurement image with its deterministic overlay.

**Phase F — Failures (US6)**: the time limits, the partial-set report, the unavailable-provider state,
and the Portuguese messages.

Each phase ends with its tests green, `ruff` clean and `mypy --strict` clean.

## Complexity Tracking

No constitution gate failed, so nothing requires justification here. The two new dependencies are not
violations — Principle IV asks that each be justified in the plan, which `research.md` §1 and §3 do —
but they are the only material additions to the project's surface and are recorded here for visibility:

| Addition | Why needed | Simpler alternative rejected because |
|---|---|---|
| `google-genai` | Claude produces no images; the feature cannot exist without an image provider | Reusing the Anthropic adapter is impossible, not merely harder |
| `Pillow` | A hard 1 MB ceiling, an exact square and deterministic measurement figures cannot be obtained by asking a provider | Trusting the provider's own format and aspect ratio cannot guarantee a limit, and one report already shows that setting being ignored |
