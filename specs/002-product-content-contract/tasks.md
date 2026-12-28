---
description: "Task list for the product content contract and the seller AI content panel"
---

# Tasks: Product Content Contract and Seller AI Content Panel

**Input**: Design documents from `specs/002-product-content-contract/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/product-content.md](./contracts/product-content.md), [quickstart.md](./quickstart.md)
**Linear Issue**: EDI-158 | **Branch**: `feat/EDI-158-product-content-contract-and-panel`

**Tests**: MANDATORY (Constitution Principle II, NON-NEGOTIABLE). Every task below names the tests
that go with it. Plain data mapping does not get tests of its own; rules do.

**Organization**: Grouped by user story, in the spec's priority order, so each story can be
implemented, tested and reviewed on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: US1–US5, matching the spec's user stories
- Every task carries its exact file path

## Path Conventions

This feature spans two repositories (plan.md → Structure Decision):

- **`voxelasduo-api`** (this repo, paths relative to its root): `contracts/`,
  `src/catalog_ai/{domain,application,infrastructure,api}`, `tests/{unit,integration,e2e}`
- **`voxelasduo-app`** (frontend, written below as `../voxelasduo-app/...`): `lib/conteudoProduto/`,
  `components/admin/`, `__tests__/`, `e2e/`

This feature builds no endpoint, so `application/`, `infrastructure/`, `api/`, `tests/integration/`,
`tests/e2e/` and `prompts/` in this repository are untouched (plan.md, Constitution gate I and III).

---

## Phase 1: Setup

**Purpose**: Make both repositories ready. No feature behaviour yet.

- [x] T001 Create the `contracts/` directory at the root of this repository and copy the Phase 1 draft from `specs/002-product-content-contract/contracts/product-content.md` to `contracts/product-content.md`, dropping the "Phase 1 draft" status line so the deliverable reads as the live contract
- [x] T002 [P] Add `heic-to` as a runtime dependency in `../voxelasduo-app/package.json` (research.md R-004) and install it
- [x] T003 [P] Add `@playwright/test`, `jsdom` and `@testing-library/react` as dev dependencies in `../voxelasduo-app/package.json` (research.md R-007) and install them
- [x] T004 Extend `../voxelasduo-app/vitest.config.ts` so component tests run under `jsdom` while the existing `node`-environment tests keep running unchanged (use a per-file environment comment or a projects split — do not switch the whole suite to `jsdom`)
- [x] T005 Create `../voxelasduo-app/playwright.config.ts` with two projects, one at a 375 px viewport and one at desktop width, both starting `npm run dev` with `NEXT_PUBLIC_CATALOG_AI_MOCK=1`
- [x] T006 [P] Document `NEXT_PUBLIC_CATALOG_AI_URL` and `NEXT_PUBLIC_CATALOG_AI_MOCK` in `../voxelasduo-app/.env.example` (research.md R-005)

**Tests for this phase**: none of its own — T002–T005 are verified by the first tests that use them
(T014, T021). Confirm `cd ../voxelasduo-app && npm test` still passes after T004 before moving on, so
a broken environment split is caught here rather than blamed on a later task.

**Checkpoint**: Both repositories install and their existing suites still pass.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The shapes both halves build against. **Blocks every user story.**

- [x] T007 Create `src/catalog_ai/domain/product_content.py` with the Pydantic v2 models from data-model.md: `Titles`, `DescriptionChunk`, `Dimensions`, `Objection`, `Objections`, `Done`, `ProductContentError`, and the `DimensionSource` and `ErrorCode` enums. No FastAPI import, no I/O, no SDK (Constitution I)
- [x] T008 Encode the field rules as Pydantic validators in the same module: short title 1–60 and long title 1–120 counted in Unicode characters (TR-1, TR-2), objections 3–5 inclusive (OR-1), objection and answer both non-empty (OR-2), and the dimension coupling — `source: unknown` forces all three measurements `null`, any other source requires all three present and `> 0` (MR-2, MR-3)
- [x] T009 [P] Create `../voxelasduo-app/lib/conteudoProduto/tipos.ts` mirroring the same shapes as TypeScript types, keeping the contract's `snake_case` field names at this boundary

**Tests for this phase** (write alongside, in `tests/unit/test_product_content_rules.py`):

- [x] T010 Unit tests for the title limits: a 60-character short title passes, 61 fails; a 120-character long title passes, 121 fails; an accented 60-character Portuguese title passes, proving characters not bytes are counted (TR-1, TR-2)
- [x] T011 Unit tests for the objection range: 2 items fail, 3 pass, 5 pass, 6 fail; an empty `objection` or an empty `answer` fails (OR-1, OR-2)
- [x] T012 Unit tests for the dimension coupling: `prompt` with all three values passes; `unknown` with all three `null` passes; `unknown` with any value present fails; `photo_estimate` with a missing or zero measurement fails (MR-2, MR-3)
- [x] T013 [P] Unit tests for `ProductContentError`: each of the five codes parses, `photo_index` is optional, and the mid-stream variant carries `status` (ER-1 shape)

**Checkpoint**: `make check` passes. The shapes exist and their rules are proven; no story is started.

---

## Phase 3: User Story 1 — The written agreement both sides build against (P1)

**Goal**: One file in this repository holds the whole agreement, and it cannot drift from the models.

**Independent test**: A developer reads `contracts/product-content.md` alone and can state the
request, the five events in order with their fields, and what each of the three failures looks like
on both delivery paths — without opening another file. Then `make test` proves the file's own
examples parse against the models.

- [x] T014 Review and finalize `contracts/product-content.md` against data-model.md, confirming it covers: the request (1–5 photos, the three media types, the 5 MB limit, the optional note, 0-based significant photo order) per FR-002; the five events and their fixed order per FR-003; every field with its limits per FR-004; both failure paths per FR-005 and FR-005a; `snake_case` stated as the convention per FR-005b; and the never-invented-dimensions rule per FR-007
- [x] T015 Confirm the four worked examples required by FR-006 are present and internally consistent with the models: the example request (§4), the complete success stream (§5), the pre-stream failures (§6), and the failure after partial output (§7), plus the unknown-dimensions example (§8)
- [x] T016 Create `tests/unit/test_contract_examples.py`: read `contracts/product-content.md` from disk, extract the fenced event-stream blocks from §5, §7 and §8, parse each `event:`/`data:` frame, and validate every payload against the matching model from `src/catalog_ai/domain/product_content.py`

**Tests for this story** (in `tests/unit/test_contract_examples.py`, written with T016):

- [x] T017 Test that §5's stream parses end to end and that its events arrive in the contract's fixed order, ending with `done` (FR-003, SC-008)
- [x] T018 Test that §7's stream ends with an `error` event carrying `provider_failed` and status 502, and that no `done` follows it (ER-1, ER-2)
- [x] T019 [P] Test that §8's dimensions payload parses with `source: unknown` and all three measurements `null` (MR-2)
- [x] T020 Test that the extraction itself is honest: assert at least one stream block was found, so a renamed section or a mangled fence fails loudly instead of the suite passing on zero examples

**Checkpoint**: `make check` passes, and deliberately breaking an example in the contract (quickstart
step A7) makes the suite fail. User Story 1 is complete and deliverable on its own.

---

## Phase 4: User Story 2 — The seller gets draft content from photos and a note (P1)

**Goal**: The panel opens on the product screen, takes photos and a note, and renders a full
streamed result against the fake.

**Independent test**: With `NEXT_PUBLIC_CATALOG_AI_MOCK=1` and no service running, open the panel at
375 px, add photos, send, and watch titles, a growing description, dimensions with their origin, and
3–5 objections arrive (quickstart Part B).

**Depends on**: Phase 2 (T009 for the types).

### Transport and the fake

- [x] T021 Create `../voxelasduo-app/lib/conteudoProduto/sse.ts`: a parser that turns a `ReadableStream` of bytes into typed events, handling multi-line `data:`, the blank-line frame terminator, CRLF and LF, and a frame split across chunk boundaries (research.md R-003)
- [x] T022 Create `../voxelasduo-app/lib/conteudoProduto/cliente.ts`: builds the multipart body (`photos` repeated in order, optional `note`), POSTs to `NEXT_PUBLIC_CATALOG_AI_URL`, reads the pre-stream status for Path A failures, and otherwise yields parsed events from T021 as an async iterable
- [x] T023 Create `../voxelasduo-app/lib/conteudoProduto/clienteFalso.ts`: the fake (research.md R-006), implementing the same interface with scripted scenarios — `sucesso`, `dimensoes_desconhecidas`, `no_photo`, `too_many_photos`, `photo_too_large`, `provider_failed_pre`, `provider_failed_mid`, `truncado` — emitting the description in several chunks with small delays so streaming is visible
- [x] T024 Create `../voxelasduo-app/lib/conteudoProduto/criarCliente.ts`: a factory returning the real client or the fake based on `NEXT_PUBLIC_CATALOG_AI_MOCK`, so the panel never reads the variables itself (FR-010, research.md R-005)

### The panel

- [x] T025 Create `../voxelasduo-app/components/admin/PainelConteudoIA.tsx` with the run state machine from data-model.md (`idle → sending → streaming → complete | failed → applied`), receiving its client by prop so tests can inject the fake (FR-017, SR-1, SR-2)
- [x] T026 Create `../voxelasduo-app/components/admin/painelConteudoIA.module.css`: bottom sheet at a narrow viewport, side panel at desktop width, following the existing admin CSS-module conventions (FR-011)
- [x] T027 Add photo intake to the panel: file picker, phone camera (`capture` attribute), gallery, and drag-and-drop on the desktop panel, with a removable thumbnail per photo and a readable refusal on the sixth (FR-012, FR-013, FR-014)
- [x] T028 Add the multi-line note field to the panel, keeping the send control visible and reachable while the on-screen keyboard is open at 375 px (FR-016)
- [x] T029 Add the result rendering to the panel: both titles with live counters against 60 and 120 and never displayed over their limit, the description joined from its chunks as it streams, the dimensions with their origin and an explicit unknown state, and 3–5 objections each with its answer (FR-018, FR-019, FR-020, FR-021)
- [x] T030 Mount the panel in `../voxelasduo-app/components/admin/ProdutoForm.tsx` behind a "Gerar com IA" button, wired through `criarCliente.ts`, so it works on both `produtos/novo` and `produtos/[id]/editar` (FR-011, research.md R-001)
- [x] T031 Add the mock scenario picker to the panel, rendered only when `NEXT_PUBLIC_CATALOG_AI_MOCK=1`, so the quickstart's Part E steps can select each failure by hand

**Tests for this story**:

- [x] T032 [P] [US2] Unit tests for the SSE parser in `../voxelasduo-app/__tests__/conteudoProduto/sse.test.ts`: a well-formed stream yields its events in order; a frame split across two chunks is reassembled; CRLF and LF both parse; multi-line `data:` is joined; a stream ending mid-frame yields no partial event (AC6 "stream parsing")
- [x] T033 [P] [US2] Unit test in the same file feeding the parser the **literal example stream text from §5 of the contract**, so the frontend parser is proven against the same source as the Python test (research.md R-006, the consequence it accepts)
- [x] T034 [P] [US2] Unit tests for the title limits in `../voxelasduo-app/__tests__/conteudoProduto/titulos.test.ts`: the counter reports the character count for accented text, and a title at or over its limit is flagged rather than silently truncated (AC6 "title length limits")
- [x] T035 [P] [US2] Unit tests for the photo count rule in `../voxelasduo-app/__tests__/conteudoProduto/contagemFotos.test.ts`: the sixth photo is refused, the five already added survive the refusal, and a duplicate counts as a second photo (AC6 "photo count rule", spec Edge Cases)
- [x] T036 [P] [US2] Unit test for the factory in `../voxelasduo-app/__tests__/conteudoProduto/criarCliente.test.ts`: the mock flag selects the fake, its absence selects the real client against the configured URL (FR-010)
- [x] T037 [US2] Playwright end-to-end in `../voxelasduo-app/e2e/painel-conteudo.spec.ts` at 375 px: press "Gerar com IA", a bottom sheet opens, add two photos, type a note, send, see the loading state, then see both titles with counters, the description growing across more than one render, the dimensions with their origin, and 3–5 objections with answers (Story 2 scenarios 1, 2, 6, 7 — Principle II end-to-end for this story)
- [x] T038 [US2] Playwright end-to-end in the same file at desktop width: the panel opens at the side rather than as a bottom sheet, and dragging a file onto it adds the photo (Story 2 scenarios 1, 3)
- [x] T039 [US2] Playwright case for the unknown-dimensions scenario: the panel states the size is unknown and shows no measurement (Story 2 scenario 8, MR-2)

**Checkpoint**: `npm test` and `npx playwright test` pass in the frontend. The seller experience is
demonstrable end to end with no service running.

---

## Phase 5: User Story 3 — Only safe, right-sized photos leave the browser (P2)

**Goal**: Every photo that leaves is JPEG, PNG or WebP, under 5 MB, longest side at most 1568 px.

**Independent test**: Drive the preparation step with a HEIC photo, an oversized photo and a corrupt
HEIC, and check what comes out: converted, shrunk, and reported while the others still go
(quickstart Part C).

**Depends on**: Phase 4 (T022 for the send path it hooks into).

- [x] T040 Create `../voxelasduo-app/lib/conteudoProduto/prepararFotos.ts` exposing one function that takes the seller's files and returns prepared files plus a per-photo failure list, implementing PP-1 to PP-6 from data-model.md
- [x] T041 Implement the HEIC/HEIF step inside a thin wrapper around `heic-to`, lazily imported so sellers who never upload a HEIC do not load the decoder (FR-025, research.md R-004)
- [x] T042 Implement the resize and re-encode step with `createImageBitmap` + `OffscreenCanvas`: scale to a longest side of at most 1568 px preserving aspect ratio, then step encoder quality down until the result is under 5 MB (FR-026, PP-2, PP-3)
- [x] T043 Implement the local format and count guards: reject a file that is not one of the accepted types before anything is sent, and report by index any photo that could not be prepared while still sending the rest; if every photo fails, do not start the run (FR-027, FR-028, PP-4, PP-5, PP-6)
- [x] T044 Wire `prepararFotos.ts` into the panel's send path so preparation runs before `cliente.ts` builds the body, with the panel showing preparation as part of its loading state

**Tests for this story**:

- [x] T045 [P] [US3] Unit tests for the HEIC step in `../voxelasduo-app/__tests__/conteudoProduto/prepararFotos.heic.test.ts`: a HEIC input comes out as `image/jpeg`; a corrupt HEIC produces a failure entry naming its index while the other photos come out prepared (FR-025, FR-028, AC6 "HEIC conversion")
- [x] T046 [P] [US3] Unit tests for the resize step in `../voxelasduo-app/__tests__/conteudoProduto/prepararFotos.resize.test.ts`: a 4000 px photo comes out at 1568 px on its longest side with aspect ratio preserved; a photo over 5 MB comes out under it; a photo already within both limits is returned unchanged (FR-026, PP-2, PP-3, AC6 "resize step")
- [x] T047 [P] [US3] Unit test asserting the output invariant across a mixed input set: every returned file's type is one of the three accepted ones and every size is under 5 MB (FR-027, SC-004)
- [x] T048 [US3] Playwright end-to-end in `../voxelasduo-app/e2e/preparacao-fotos.spec.ts`: add the HEIC and oversized fixtures, send, and assert from the intercepted request that every photo part is an accepted type and under the size limit (Story 3 scenarios 1–3, Principle II end-to-end for this story)
- [x] T049 [US3] Playwright case for the corrupt HEIC: the panel names the photo that could not be prepared and the request still carries the remaining photos (Story 3 scenario 4)

**Checkpoint**: Nothing outside the three formats or over 5 MB can leave the browser, proven by test
rather than by inspection.

---

## Phase 6: User Story 4 — The seller applies the draft to the product form (P2)

**Goal**: The long title gets an optional field of its own, and "Apply to product" fills all four
field groups from the panel's current values, saving nothing.

**Independent test**: With a finished result on screen, press "Aplicar ao produto" and check the
form's Nome, Título Shopee, Descrição, Comprimento, Largura and Altura, then confirm nothing was
saved. Separately, open a product saved before this feature and confirm it opens, edits and saves
with an empty long title (quickstart Part D).

**Depends on**: Phase 4 (a finished result to apply).

### The optional long-title field (FR-031–FR-036, research.md R-002, data-model.md LT-1..LT-7)

Threaded through the five files that already handle every other optional product field. Each has an
existing test file beside it.

- [x] T050 Add `tituloShopee?: string` to the `Produto` interface in `../voxelasduo-app/lib/models/produto.ts`, documented `ausente = não preenchido (EDI-158)` in the style of the neighbouring optional fields, plus `export const LIMITE_TITULO_SHOPEE = 120` beside `LIMITE_TITULO_META` (LT-1, LT-7)
- [x] T051 Map the field in `../voxelasduo-app/lib/produtos/produtoFormulario.ts` as `tituloShopee: produto.tituloShopee ?? ""`, mirroring the existing `metaTitulo: produto.metaCatalogo?.titulo ?? ""` line (LT-2)
- [x] T052 Add the 120-character check to `../voxelasduo-app/lib/produtos/validation.ts`, mirroring the `LIMITE_TITULO_META` check already there, with a readable Portuguese message naming the Shopee limit (FR-035, LT-4)
- [x] T053 Carry the field through `../voxelasduo-app/app/api/produtos/route.ts` (create) and `../voxelasduo-app/app/api/produtos/[id]/route.ts` (update), applying the `.trim() || undefined` treatment the routes already use for `linkModelo3d` so an empty field is written as **absent, never as `""`** (LT-3 — this is the one trap in the whole change; without it every save silently backfills an empty string into every product it touches)
- [x] T054 Add the long-title field to `../voxelasduo-app/components/admin/ProdutoForm.tsx` with a live `n/120` counter, mirroring the `nome` counter already in that file, labelled so it reads as optional (FR-031, LT-6)

### Applying the draft

- [x] T055 Create `../voxelasduo-app/lib/conteudoProduto/aplicarAoFormulario.ts` mapping a finished result to the form's fields per data-model.md: `titles.short` → `nome`, `titles.long` → `tituloShopee`, the joined description → `descricao`, and the three measurements → `embalagemEnvio.comprimentoCm` / `larguraCm` / `alturaCm` as strings
- [x] T056 Implement AR-1 in the same module: when `source` is `unknown`, leave the three measurement fields untouched rather than clearing them
- [x] T057 Add the "Aplicar ao produto" control to the panel, available only in the `complete` state, applying the values currently shown including the seller's own edits (FR-029, AR-2, SR-1)
- [x] T058 Wire the control into `../voxelasduo-app/components/admin/ProdutoForm.tsx` so it writes to form state only, with no save and no request, and state in the panel which fields applying overwrites (FR-030, AR-3)

**Tests for this story**:

- [x] T059 [P] [US4] Unit tests for the empty-string discipline in `../voxelasduo-app/app/api/produtos/route.test.ts` and the `[id]` route's test file: a payload with `tituloShopee: ""` writes **no** `tituloShopee` key; a payload with whitespace only does the same; a payload with real text writes it (LT-3 — the trap named in T053)
- [x] T060 [P] [US4] Unit tests for products saved before this feature in `../voxelasduo-app/lib/produtos/produtoFormulario.test.ts`: a `Produto` object with no `tituloShopee` key maps to an empty form field without error, and round-trips back to absent rather than `""` (FR-034, LT-2, SC-009)
- [x] T061 [P] [US4] Unit tests for the length rule in `../voxelasduo-app/lib/produtos/validation.test.ts`: 120 characters passes, 121 is refused with the Shopee message, empty passes because the field is optional, and an accented 120-character title passes (FR-032, FR-035, LT-4)
- [x] T062 [P] [US4] Unit tests for the mapping in `../voxelasduo-app/__tests__/conteudoProduto/aplicarAoFormulario.test.ts`: each result field lands in its named form field including `titles.long` → `tituloShopee`; measurements are written as strings the form's decimal inputs accept; `source: unknown` leaves the measurement fields exactly as they were (AR-1)
- [x] T063 [P] [US4] Unit test that the values applied are the panel's current values, so an edit made before applying is the value that lands (Story 4 scenario 3, AR-2)
- [x] T064 [US4] Playwright end-to-end in `../voxelasduo-app/e2e/aplicar-ao-produto.spec.ts`: run a generation against the fake, edit the short title in the panel, apply, assert all four field groups hold the applied values, and assert no save request was issued (Story 4 scenarios 1–3, Principle II end-to-end for this story)
- [x] T065 [US4] Playwright case for the save round trip: apply a draft, save the product, reopen it, and assert the long title is still there (Story 4 scenarios 4–5, FR-033, LT-5, SC-010)
- [x] T066 [US4] Playwright case for a pre-existing product: open a product seeded without the field, assert the long-title field is empty, save without filling it, and assert the save succeeds and writes no empty value (Story 4 scenario 6, FR-034, LT-2)

**Checkpoint**: The draft reaches the form including the long title, the long title survives a save,
products saved before this feature are untouched, and applying persists nothing by itself.

---

## Phase 7: User Story 5 — Every failure reads clearly to the seller (P2)

**Goal**: Each failure shows its own readable message, on both delivery paths, and the seller can
retry without reopening the panel.

**Independent test**: Trigger each of the fake's failure scenarios in turn and read the messages
(quickstart Part E).

**Depends on**: Phase 4 (the panel) and T023 (the fake's failure scenarios).

- [x] T067 Add failure handling to the panel for Path A: read the pre-stream status and body from `cliente.ts` and map each code to its own Portuguese message — one for the photo-set problems, one for photo size, one for the generation failing (FR-022, ER-3)
- [x] T068 Add failure handling for Path B: an `error` event mid-stream terminates the run, replaces the in-progress result, and leaves "Aplicar ao produto" unavailable (FR-005a, ER-1, ER-2, Story 5 scenario 4)
- [x] T069 Add the incomplete-run case: a stream that ends with neither `done` nor `error`, or an event arriving out of the fixed order, goes to `failed` with a message distinct from the three named failures (FR-024, SR-1, SR-2)
- [x] T070 Make send available again after a failure as soon as the seller changes a photo or the note, without closing and reopening the panel (FR-023, Story 5 scenario 5)
- [x] T071 Abandon the run when the panel is closed during `sending` or `streaming`, applying nothing to the form (SR-3, spec Edge Cases)

**Tests for this story**:

- [x] T072 [P] [US5] Unit tests for the code-to-message mapping in `../voxelasduo-app/__tests__/conteudoProduto/mensagensErro.test.ts`: all five codes produce a non-empty Portuguese message, and the three named failures produce three distinct messages (FR-022, ER-3)
- [x] T073 [P] [US5] Unit tests for run termination in `../voxelasduo-app/__tests__/conteudoProduto/estadoExecucao.test.ts`: an `error` event ends the run with no `done` expected; a stream ending without `done` reaches `failed`; an out-of-order event reaches `failed` (ER-1, SR-1, SR-2)
- [x] T074 [US5] Playwright end-to-end in `../voxelasduo-app/e2e/falhas-painel.spec.ts` covering each of the three named failures on Path A, asserting three distinct readable messages (Story 5 scenarios 1–3, Principle II end-to-end for this story)
- [x] T075 [US5] Playwright case for the mid-stream failure: the titles appear, then the failure message replaces the partial result, and "Aplicar ao produto" never becomes available (Story 5 scenario 4)
- [x] T076 [US5] Playwright case for retry: after a failure, change a photo and send again without reopening the panel (Story 5 scenario 5)
- [x] T077 [P] [US5] Playwright case for closing the panel mid-run: reopening shows no half-finished result and the form is untouched (SR-3)

**Checkpoint**: No failure leaves the seller with a blank panel or a code.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [x] T078 Run `make check` in this repository: `ruff check`, `ruff format --check`, `mypy src` and `pytest` all pass (Constitution Quality Gates)
- [ ] T079 Run `npm test` and `npm run e2e` in `../voxelasduo-app`; all pass. **Status: `npm test` passes (1587 of 1588; the one failure is in `app/api/pedidos/[id]/route.test.ts` and fails on `main` too) and `npm run e2e` passes (45 cases, 4 skipped by viewport). `npm run lint` cannot pass and is left for the product owner: Next 16 removed `next lint`, so the script resolves to `next <dir>` and errors, and the repository has no ESLint configuration to replace it with. Adding one is a repository-wide decision, not part of EDI-158.**
- [x] T080 [P] Confirm no secret or personal data appears in the new code, the fixtures or the contract examples (Constitution Quality Gates)
- [x] T081 [P] Verify `contracts/product-content.md` §9 still describes the real test file name and path after implementation, so the contract's own claim about being executable is true
- [x] T082 Grep the frontend for every place a product is written and confirm none of them can emit `tituloShopee: ""` — T053 covers the two product routes, but a seed script or an import path that builds a `Produto` by hand would bypass it (FR-034, LT-3)
- [ ] T083 Walk [quickstart.md](./quickstart.md) Parts A–E by hand and record the result of each step, including step A7's deliberate contract break and Part D's pre-existing-product check (Constitution Principle V — the feature is not done until the human runs this)

---

## Dependencies

```text
Phase 1 (Setup)
   └─> Phase 2 (Foundational: the shapes)  ← BLOCKS EVERYTHING
          ├─> Phase 3  US1  Contract              (P1, independent, MVP)
          └─> Phase 4  US2  Panel + fake          (P1, needs T009)
                 ├─> Phase 5  US3  Photo prep     (P2, needs T022)
                 ├─> Phase 6  US4  Field + apply  (P2, needs a finished result)
                 │       T050 → T051 → T052 → T053 → T054   (the field, in order)
                 │       T050 → T055 → T057 → T058          (the apply path)
                 └─> Phase 7  US5  Failures       (P2, needs T023)
                        └─> Phase 8  Polish
```

**Inside Phase 6**: T050 (the field on the record) blocks everything else in the phase — the form
mapping, the validation, the routes, the form field and the apply mapping all reference it. T053 (the
routes) is what makes FR-034 true and should not be deferred: until it lands, every save writes an
empty string into the record.

**Story independence**: US1 is fully independent of the frontend and could ship alone. US3, US4 and
US5 each depend on US2's panel but not on each other, so after Phase 4 they can proceed in parallel
by different people.

## Parallel Execution Examples

**Phase 1**: T002, T003 and T006 touch different files and can run together.

**Phase 2**: T009 (frontend types) runs in parallel with T007–T008 (Python models); among the tests,
T013 is independent of T010–T012.

**Phase 4**: the unit tests T032–T036 are five separate files and run together once T021–T024 exist.

**Phase 5**: T045, T046 and T047 are separate files and run together once T040–T043 exist.

**Phase 6**: the field tasks T050–T054 are sequential (each layer depends on the one before it), but
T055–T058 touch different files and can proceed once T050 defines the field. Among the tests, T059,
T060 and T061 cover the field in three separate existing test files and run together; T062 and T063
cover the mapping and run together with them.

**After Phase 4**: Phases 5, 6 and 7 are independent of each other.

## Implementation Strategy

**MVP**: Phases 1–3 only. That delivers User Story 1 — the contract, executable and tested — which
is the half the future endpoint and the panel both build against, and it is reviewable without the
frontend running.

**Increment 2**: Phase 4. The seller experience becomes demonstrable end to end against the fake.

**Increment 3**: Phases 5–7 in any order, then Phase 8.

Each phase ends with its tests green before the next starts (Constitution, Development Workflow 5).
No test is skipped, disabled or weakened to make a phase pass.

## Task Count

| Phase | Story | Tasks | Of which tests |
|---|---|---|---|
| 1 Setup | — | T001–T006 (6) | 0 |
| 2 Foundational | — | T007–T013 (7) | 4 |
| 3 Contract | US1 | T014–T020 (7) | 4 |
| 4 Panel | US2 | T021–T039 (19) | 8 |
| 5 Photo prep | US3 | T040–T049 (10) | 5 |
| 6 Long-title field + apply to form | US4 | T050–T066 (17) | 8 |
| 7 Failures | US5 | T067–T077 (11) | 6 |
| 8 Polish | — | T078–T083 (6) | 2 gates + manual flow |
| **Total** | | **83** | **37 test tasks** |

Phase 6 grew from 8 tasks to 17 when the long-title field came into scope: 5 implementation tasks
threading the optional field through the record, the form mapping, validation, both save routes and
the form itself, plus 3 more tests — the empty-string discipline (T059), products saved before this
feature (T060) and the length rule (T061) — and 2 more Playwright cases for the save round trip
(T065) and a pre-existing product (T066).
