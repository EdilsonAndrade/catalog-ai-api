# Implementation Plan: Product Content Contract and Seller AI Content Panel

**Branch**: `feat/EDI-158-product-content-contract-and-panel` | **Date**: 2026-12-28 | **Spec**: [spec.md](./spec.md)
**Spec Directory**: `specs/002-product-content-contract` | **Linear Issue**: EDI-158
**Input**: Feature specification from `specs/002-product-content-contract/spec.md`

> **Note on the branch name**: the Spec Kit scripts expect a `NNN-name` branch. This project's
> `CLAUDE.md` fixes branch names as `feat/<issue-id>-short-title`, which takes precedence, so the
> scripts are run with `SPECIFY_FEATURE=002-product-content-contract` instead. The spec directory
> carries the number; the branch carries the issue id.

## Summary

Deliver the two halves of the seller's AI content feature that can exist before the generation
service does: a written, executable contract in this repository, and the seller-facing panel in the
frontend running against a fake that follows that contract exactly.

The approach: fix the wire shapes once as Pydantic models in this repository's `domain` layer and
write `contracts/product-content.md` around them, with a Python test that parses the document's own
example stream against those models so the prose cannot drift from the shapes. In the frontend, add
the panel to the existing admin product form, a client interface with two implementations (real and
fake) chosen by configuration alone, and the browser-side photo preparation that guarantees only
JPEG/PNG/WebP under 5 MB ever leave. No endpoint and no AI provider call are built here.

The feature also adds **one optional field** to the frontend's product record — the long (Shopee,
120-character) title, which has no home today — so that "Apply to product" has somewhere to put it
and the generated title survives a save. This is the single persistence change in scope, decided by
the product owner after the first version of this plan raised it as an open question; it follows the
same optional-field-with-no-migration pattern the record already uses for the Meta catalogue title
(research.md R-002).

## Technical Context

**Language/Version**: Python 3.12+ (this repository); TypeScript 5.7 / React 19 / Next.js 16 (frontend)
**Primary Dependencies**: Pydantic v2 (already present — no new Python dependency). Frontend adds `heic-to` (runtime), `@playwright/test`, `jsdom`, `@testing-library/react` (dev) — each justified in [research.md](./research.md) R-004 and R-007
**Storage**: Nothing is persisted by this repository. The frontend's existing MongoDB product record gains one optional string field (`tituloShopee`), with no migration and no change to any existing field
**Testing**: `pytest` here; `vitest` (unit) and Playwright (end-to-end) in the frontend
**Target Platform**: Mobile web first (375 px viewport), desktop second; the Python half is library-only
**Project Type**: Shared contract + web UI across two repositories
**Performance Goals**: The seller sees the loading state immediately on send and the first result as soon as it arrives; the fake inserts visible delays so streaming is demonstrable. No throughput target — no service is built
**Constraints**: Only JPEG/PNG/WebP, ≤5 MB, longest side ≤1568 px may leave the browser; 1–5 photos; short title ≤60 and long title ≤120 characters; dimensions never invented
**Scale/Scope**: One seller, one product, one run at a time. 1 contract document + ~2 Python modules + ~8 frontend modules + 1 optional field threaded through 5 existing frontend files

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design — results identical.*

| # | Principle | Gate | Status |
|---|-----------|------|--------|
| I | Clean Architecture, Modular Python | Does the design place each piece in `domain` / `application` / `infrastructure` / `api`, with dependencies pointing inward and every external service behind a `typing.Protocol` port? | **PASS** |
| II | Tests per Business Rule (NON-NEGOTIABLE) | Does every business rule get unit tests, every boundary-crossing use case an integration test, and every user story an end-to-end test through the HTTP API? | **PASS (with a recorded deviation)** |
| III | Reliable AI Agents | Do all LLM calls go through the single typed adapter, with versioned prompt files, Pydantic-validated output (retry once, then a clear error), no live model in tests, dry-run by default for external side effects, and logging of input/tool calls/output/errors without secrets? | **PASS (vacuous)** |
| IV | Simplicity and Type Safety | Is this the simplest design that meets the spec, with every new dependency justified and declared in `pyproject.toml`, full type hints, and config/secrets via `pydantic-settings`? | **PASS** |
| V | Human Validation Flow | Does the plan end with a manual test flow (prerequisites, test data, numbered steps, expected results, test commands) for the human to run? | **PASS** |

**Gate notes:**

- **I — PASS.** This repository gains exactly one module, `src/catalog_ai/domain/product_content.py`:
  entities and their rules, importing only `pydantic` and the standard library. No FastAPI, no SDK,
  no I/O, nothing pointing outward. No port is needed because this feature reaches no external
  service — the one boundary that exists (the panel calling the future endpoint) is described in the
  contract document, not crossed in code.
- **II — PASS, with the cross-repository split recorded in Complexity Tracking.** Every business
  rule in this repository gets a `pytest` unit test. Stories 2–5 are UI stories, so Principle II's
  "Playwright when a UI is part of the story" applies and this feature installs Playwright in the
  frontend to satisfy it. Story 1 has no HTTP endpoint to exercise, so its end-to-end test is the
  test that parses `contracts/product-content.md`'s own example stream against the shared models.
  No integration test is needed: nothing in this feature crosses a boundary in code.
- **III — PASS, vacuously.** This feature makes no LLM call, ships no prompt and performs no action
  with external side effects, so nothing here can violate the principle. It also actively supports
  it: the contract forbids invented dimensions (FR-007) and fixes the output shapes the future
  adapter will have to validate its model output against, which is exactly the typed-output
  requirement the principle imposes on the next item.
- **IV — PASS.** No new Python dependency; Pydantic v2 is already in `pyproject.toml`. Full type
  hints and `mypy --strict` apply to the new module as to the rest of `src/`. No configuration or
  secret is introduced in this repository. The frontend's four new dev dependencies and one runtime
  dependency are each justified in research.md (R-004, R-007) and are the minimum that satisfies
  FR-025 and Principle II. No test credential is committed: the end-to-end admin is generated per
  run into a throwaway in-memory database (`e2e/global-setup.ts`). The frontend's two configuration values are public, non-secret
  `NEXT_PUBLIC_*` variables (R-005).
- **V — PASS.** [quickstart.md](./quickstart.md) is the manual test flow: prerequisites, test data
  including the photo fixtures, numbered steps at both viewports, the expected result of each step,
  and the commands that run the automated tests in both repositories.

**Technology Defaults**: confirmed for this repository — Python 3.12+, `uv`, Pydantic v2, pytest,
`ruff`, `mypy --strict`. FastAPI and `httpx` are present but unused by this feature, because it
builds no endpoint. The frontend half necessarily departs from the Python defaults; that is inherent
to the repository split declared in `CLAUDE.md`, not a choice made by this plan.

## Project Structure

### Documentation (this feature)

```text
specs/002-product-content-contract/
├── spec.md              # Feature specification (with Clarifications)
├── plan.md              # This file
├── research.md          # Phase 0 output — R-001..R-008
├── data-model.md        # Phase 1 output — entities, fields, rules
├── quickstart.md        # Phase 1 output — the manual test flow (Principle V)
├── contracts/
│   └── product-content.md   # Phase 1 draft of the deliverable contract
├── checklists/
│   └── requirements.md  # Spec quality checklist
└── tasks.md             # Phase 2 output (/speckit.tasks)
```

### Source Code

**This repository** (`voxelasduo-api`):

```text
contracts/
└── product-content.md          # THE DELIVERABLE (FR-001) — promoted from specs/.../contracts/

src/catalog_ai/
├── domain/
│   └── product_content.py      # NEW: result + error shapes and their rules (Pydantic, no I/O)
├── application/                # untouched — no use case in this feature
├── infrastructure/             # untouched — no adapter in this feature
└── api/                        # untouched — no endpoint in this feature

tests/
├── unit/
│   ├── test_product_content_rules.py    # NEW: the shapes' rules
│   └── test_contract_examples.py        # NEW: parses contracts/product-content.md (SC-008)
├── integration/                # untouched — nothing crosses a boundary
└── e2e/                        # untouched — no endpoint to exercise
```

**Frontend repository** (`../voxelasduo-app`):

```text
lib/conteudoProduto/
├── tipos.ts                    # TS mirror of the contract shapes
├── cliente.ts                  # real client: multipart POST + streamed response
├── clienteFalso.ts             # the fake (R-006): scripted results + all failures
├── criarCliente.ts             # factory: env flag picks real or fake (FR-010)
├── sse.ts                      # SSE frame parser (own, ~40 lines — R-003)
├── prepararFotos.ts            # HEIC→JPEG + resize + format/size guarantee (FR-025..028)
└── aplicarAoFormulario.ts      # maps a finished result onto the form's fields (FR-029)

components/admin/
├── PainelConteudoIA.tsx        # the panel: bottom sheet (mobile) / side panel (desktop)
├── painelConteudoIA.module.css
└── ProdutoForm.tsx             # MODIFIED: "Generate with AI" button, apply wiring,
                                #           long-title field + counter

# The one optional field (FR-031..FR-036), threaded through existing files:
lib/models/produto.ts           # MODIFIED: tituloShopee?: string + LIMITE_TITULO_SHOPEE
lib/produtos/produtoFormulario.ts  # MODIFIED: produto → form mapping
lib/produtos/validation.ts      # MODIFIED: 120-character check
app/api/produtos/route.ts       # MODIFIED: carry the field on create
app/api/produtos/[id]/route.ts  # MODIFIED: carry the field on update

__tests__/conteudoProduto/      # vitest units (AC6)
e2e/                            # Playwright: Stories 2–5 against the fake
```

**Structure Decision**: The feature spans the two repositories declared in `CLAUDE.md`. This
repository keeps the spec, the plan, the tasks and the contract — the contract document is the
deliverable named by FR-001 and lives at `contracts/product-content.md` at the repository root, with
its Phase 1 draft under `specs/002-product-content-contract/contracts/` and promoted during
implementation. The only source change here is one `domain` module, which keeps Principle I's layer
rules trivially satisfied. The panel, the fake and the panel's tests live in the frontend beside the
product form they extend, following that repository's existing Portuguese naming; the contract's
`snake_case` wire names stay confined to `tipos.ts` and the two clients.

The long-title field adds no new frontend module: it threads one optional value through the five
files that already handle every other optional product field, each of which has an existing test file
beside it. The field is a *product* field that the panel can fill, not a panel artifact, so it lives
with the product record and not under `lib/conteudoProduto/`.

## Phase 1 Design Outputs

| Artifact | What it fixes |
|---|---|
| [data-model.md](./data-model.md) | The seven entities, their fields, their rules and the run's state transitions |
| [contracts/product-content.md](./contracts/product-content.md) | The draft of the deliverable: request, five events in order, both failure paths, worked examples |
| [quickstart.md](./quickstart.md) | The Principle V manual test flow and the automated test commands |

## Implementation Sequence

The user story priorities in the spec drive the order, and each step ends with its tests green:

1. **Story 1 (P1) — the agreement.** The domain models, the contract document written around them,
   and the two Python tests. Independently valuable and blocks nothing else from being reviewed.
2. **Story 2 (P1) — the panel.** TS types, SSE parser, client interface, the fake, the factory, then
   the panel UI and its mount in `ProdutoForm.tsx`. Demonstrable end to end against the fake.
3. **Story 3 (P2) — photo preparation.** `prepararFotos.ts` and its units, wired into the send path.
4. **Story 4 (P2) — apply to product.** The optional long-title field threaded through the record,
   the form mapping, validation and both save routes first — it is the field the apply step needs —
   then `aplicarAoFormulario.ts` and the form wiring.
5. **Story 5 (P2) — failures.** Both delivery paths surfaced in the panel, with the fake's failure
   scenarios driving the Playwright cases.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Principle II's tests are split across two repositories, and this repository's `pytest` suite covers only Story 1 | The feature's own definition puts the contract in this repository and the panel in the frontend (`CLAUDE.md`, and EDI-158 itself). Tests have to sit with the code they test, so Stories 2–5 are tested in the frontend with `vitest` and Playwright while Story 1 is tested here | Keeping all tests here would mean testing frontend code from a Python suite with no browser — it cannot run the HEIC conversion, the resize or the panel. Putting the contract in the frontend instead would contradict FR-001 and the issue's own statement that the contract belongs in the back-end repo |
| Story 1's "end-to-end test" is a document-parsing test rather than an HTTP test with `httpx` | Principle II asks for an end-to-end test of each story's main flow through the HTTP API, but this story's deliverable *is* a document and this feature deliberately builds no endpoint (explicitly out of scope). Parsing the document's own example stream against the shared models is the strongest available check and is what makes the contract executable (SC-008) | An `httpx` test needs an endpoint; adding one would import the work the spec puts out of scope and would test a stub rather than the contract. Leaving Story 1 untested would breach the non-negotiable principle outright |
| Four new dev dependencies and one runtime dependency in the frontend, Playwright among them | `heic-to` because browsers cannot decode HEIC at all (R-004); Playwright because Principle II requires an end-to-end test for UI stories and the frontend has no browser testing (R-007) — confirmed by the product owner as part of this item's frontend work; `jsdom` + `@testing-library/react` because the existing `vitest` environment is `node` and cannot render a component; `mongodb-memory-server` because the end-to-end tests need a database they may write to, and the only one configured is the live store's | Platform APIs alone cannot decode HEIC, so FR-025 is unachievable without the first. Component tests without Playwright would leave Stories 2–5 short of the non-negotiable end-to-end requirement and would not satisfy AC6's "runs end to end against the local mock" |
| A persistence change — one optional field on the product record — inside a feature whose spec otherwise excludes persistence changes | Without a field, the generated 120-character Shopee title is produced and discarded on every run, leaving the seller to paste it outside the system — the exact manual work this feature removes. Decided by the product owner; the spec's Out of Scope section was narrowed to this one field (FR-031..FR-036) rather than left contradicted | Panel-only with a copy control was the original design and was overturned: it made the long title disposable. Reusing `metaCatalogo.titulo` would corrupt the Facebook/Instagram feature and impose the wrong limit. A migration adding the key to every product is forbidden by FR-034 and would rewrite every document to express what the key's absence already says |
| The end-to-end tests own a throwaway MongoDB instead of using the configured one | Two cases save a real product (T065, T066) and all of them log in, and the database in `.env.local` is the live store's Atlas cluster. `e2e/global-setup.ts` starts `mongodb-memory-server`, seeds an admin with a per-run generated e-mail and password, seeds the one pre-existing product FR-034 needs, and stops it at the end. Decided by the product owner on 2026-12-28: never connect the tests to Atlas | Asking for a separate development URI leaves the promise depending on whoever runs the suite. Pointing at Atlas would create test products and a test login in the store's own data. Skipping the two saving cases would leave FR-033 and FR-034 — the whole point of the new field surviving a save — unproven |
| The suite runs as two Playwright invocations, and the web servers are declared per project | The mock flag is a `NEXT_PUBLIC_*` value baked at build time, so the panel needs one server with the fake on and one with it off, and Next 16 refuses a second `next dev` in the same directory, so they cannot be up at once. `npm run e2e` runs `celular` + `desktop`, then `preparacao`. The servers sit on the projects rather than at the top of the config because a top-level `webServer` starts **before** `globalSetup` and would inherit the Atlas URI | A single server cannot serve both halves: the photo-preparation cases have to read the outgoing multipart request, and the fake never reaches the network. Having production code read a test flag from `window` would put a test path inside the app |

## Resolved Decision: the long title gets a field

**Decided by the product owner on 2026-12-28. No open decisions remain.**

The first version of this plan raised it as a question: the product form had `nome` (capped at 60 for
Mercado Livre), `descricao` and the three `embalagemEnvio` measurements, but nothing for a
120-character Shopee title, so the plan proposed showing it in the panel with a copy control and not
persisting it.

The answer: **add the field.** An optional `tituloShopee` on the product record and a matching field
in the form, filled by "Apply to product". Products saved before this feature keep working untouched,
with no migration. The spec's Out of Scope section was narrowed to carve out exactly this field and
nothing more (FR-031 to FR-036); every other aspect of persistence stays out of scope, including
publishing the title to Shopee.

**Why this is a low-risk change rather than a scope explosion** (research.md R-002):

- The record already carries five optional fields added this way (`metaCatalogo`, `fichaTecnica`,
  `embalagemEnvio`, `precosCanais`, `taxasCanais`), none with a migration.
- `MetaCatalogoProduto.titulo?` is the same thing for a different marketplace: optional, limited by a
  constant, absent-means-unfilled.
- A MongoDB document without the key simply lacks it, so "no migration" is the natural behaviour
  rather than something to engineer around — provided the save path converts `""` back to absent
  (data-model.md LT-3), which is the one trap and has its own test (T059).

This does **not** change the Constitution Check: the field lives entirely in the frontend, touches no
Python layer, adds no dependency and introduces no secret.

## Post-Design Constitution Re-Check

Re-evaluated after the Phase 1 artifacts were written, and again after the long-title field was
brought into scope: all five gates hold unchanged. The design adds no Python dependency, no layer
crossing, no LLM call, no secret and no endpoint, and the manual test flow exists.

Complexity Tracking now records four deviations rather than three. The fourth — the persistence
change — is a product-owner decision, not a design compromise, and it is confined to the frontend: it
touches no Python layer, so gates I, III and IV are unaffected, and it arrives with its own tests
(T059–T061 unit, T065–T066 end-to-end), so gate II is satisfied rather than strained.
