---

description: "Task list for Real Product Content Generation (EDI-159)"
---

# Tasks: Real Product Content Generation

**Input**: Design documents from `specs/003-product-content-generation/`
**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)
**Branch**: `feat/EDI-159-real-product-content-endpoint` | **Linear Issue**: EDI-159

**Tests**: MANDATORY (Constitution Principle II, NON-NEGOTIABLE). Every business rule gets unit
tests, every boundary-crossing use case gets an integration test, and every user story gets at least
one end-to-end test through the HTTP API with `httpx`. Plain Pydantic models and straight data
mapping get no tests of their own. Every implementation task below names the tests that go with it,
and a task is done only when those tests pass.

**Organization**: Grouped by user story, so each story can be implemented, tested and demonstrated on
its own.

## Scope of the 2026-12-28 implementation run

Decision (asked and answered during `/speckit.implement`): this run delivers **Phase 1 (Setup),
Phase 2 (Foundational) and Phase 3 (User Story 1)** — T001–T025 — and stops at the MVP checkpoint.
Phase 2 is included because it is marked as blocking every story and User Story 1 cannot be built
without it. T026–T048 (US2–US5 and Polish) are left for a later run.

Two consequences of stopping at T025, both by design of the task split and not defects of it:

- a request that breaks the agreement is not yet turned into the contract's JSON refusal — that is
  T032 in User Story 3 — so `RequestRejected` currently escapes the endpoint;
- a provider failure is not yet mapped to its two delivery paths, and the two time limits are not
  yet enforced — T035 and T037 in User Story 4.

One change the live API forced on the design, made during T019 and recorded in
`contracts/facts-tool-schema.md`: the facts tool's `objecoes` array no longer declares
`minItems: 3` / `maxItems: 5`. A strict tool carrying either is rejected outright with
`400 tools.0.custom: For 'array' type, 'minItems' values other than 0 or 1 are not supported`, so
the declaration made **every** call fail. The range is now asked for in the field's description and
is still enforced where the plan always said it really is -- by the use case, in T028.

One task moved between phases. T015 binds `AnthropicLlm` to `ProductContentLlmPort`, and
`mypy --strict` rejects that binding until T019 has given the adapter the port's two methods — so
T015 cannot be green on its own at the Phase 2 checkpoint. It is landed with T019 in Phase 3
instead. Phase 2's checkpoint is unaffected: the rules, the port, the encoder and the stand-ins all
exist without it.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel — different files, no dependency on an unfinished task
- **[Story]**: the user story the task serves (US1–US5); Setup, Foundational and Polish carry none

## Path Conventions

- **Source**: `src/catalog_ai/{domain,application,infrastructure,api}`
- **Prompts**: `prompts/` — versioned files, never strings in logic
- **Tests**: `tests/{unit,integration,e2e}`, plus `tests/live/` for the one opt-in live test
  (justified in plan.md → Complexity Tracking)

---

## Phase 1: Setup

**Purpose**: the one dependency this feature needs, and the home for the opt-in live test.

- [X] T001 Confirm `python-multipart>=0.0.37` is in `[project.dependencies]` in `pyproject.toml` and installed (`uv sync`) — FastAPI raises at import time on a `File`/`Form` parameter without it. It was added to `pyproject.toml` and `uv.lock` during planning, so this is a check; add it if it is gone *(tests: none of its own; proven by T024, whose endpoint tests cannot even import the router until this is in place)*
- [X] T002 [P] Create `tests/live/__init__.py` and `tests/live/conftest.py`, where the fixture skips the whole directory unless `RUN_LIVE_TESTS=1`, so no routine `uv run pytest` can ever bill an API call *(tests: `uv run pytest tests/live` reports "skipped", and `RUN_LIVE_TESTS=1 uv run pytest tests/live --collect-only` lists the test)*

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the pure rules, the port and the test stand-ins every story below depends on.

**⚠️ CRITICAL**: no user story work starts until this phase is complete.

Every task here is written test-first: the test is added and **must fail** before the code is
written (Principle II).

- [X] T003 [P] Write failing unit tests for the title rule in `tests/unit/test_product_content_rules.py`: a title inside its limit is returned unchanged; one over the limit is cut at the last whole word and never mid-word; a single word longer than the limit is cut hard at the limit rather than returned empty; trailing whitespace and a dangling comma are stripped; accented Portuguese counts as characters, not bytes, so a 60-character accented title survives; `fit_titles` applies 60 to `short` and 120 to `long` and returns a valid `Titles`
- [X] T004 Implement `fit_title(text, limit)` and `fit_titles(draft)` in `src/catalog_ai/domain/product_content.py` *(tests: T003; FR-010, FR-011)*
- [X] T005 [P] Write failing unit tests for format sniffing in `tests/unit/test_product_content_rules.py`: JPEG, PNG and WebP magic bytes each return their media type; an empty body, a PDF header and a truncated RIFF header all return `None`
- [X] T006 Implement `sniff_media_type(data)` in `src/catalog_ai/domain/product_content.py` — magic bytes only, no new dependency *(tests: T005; FR-018)*
- [X] T007 [P] Write failing unit tests for request validation in `tests/unit/test_product_content_rules.py`: zero parts raises `no_photo` with `photo_index` `None`; six parts raise `too_many_photos`; a part whose bytes are not an accepted image raises `unsupported_format` naming its index; a part over `MAX_PHOTO_BYTES` raises `photo_too_large` naming its index; a photo declared `image/jpeg` whose bytes are PNG is refused; exactly five photos each exactly at the size limit are accepted; the index reported is the **first** offending photo in received order
- [X] T008 Implement `Photo`, `RequestRejected` and `validate_photos(parts)` in `src/catalog_ai/domain/product_content.py`, per data-model.md §3 *(tests: T007; FR-001, FR-018, FR-019)*
- [X] T009 [P] Add `DraftTitles`, `ProductFacts`, `FIRST_RESULT_TIMEOUT_SECONDS = 30` and `TOTAL_RUN_TIMEOUT_SECONDS = 120` to `src/catalog_ai/domain/product_content.py` — leave every existing shape untouched *(tests: no tests of their own, being plain shapes and constants; exercised by T003–T008 and T020)*
- [X] T010 [P] Create `src/catalog_ai/application/errors.py` with `ProviderFailure`, carrying a readable Portuguese message and never the provider's own text *(tests: covered by T020 and T037)*
- [X] T011 Add `ProductContentLlmPort` to `src/catalog_ai/application/ports.py` with the two async operations from data-model.md §4, leaving `LlmPort` unchanged so `RaisingLlm` and `StubLlm` keep satisfying it *(tests: the existing `tests/unit/test_architecture.py` must stay green, proving `application` still imports nothing forbidden)*
- [X] T012 [P] Write failing unit tests for the SSE encoder in `tests/unit/test_sse.py`: one event renders as `event: <name>\ndata: <json>\n\n`; the JSON is compact and `snake_case`; a non-ASCII Portuguese character survives unescaped; `done` renders with `{}`; the encoder's output for the contract's own example payloads matches `contracts/product-content.md` §5 line for line
- [X] T013 Implement the encoder in `src/catalog_ai/api/sse.py` *(tests: T012; FR-002, FR-003)*
- [X] T014 [P] Extend `tests/fakes.py` with `FakeProductContentLlm`: canned facts and description chunks, a recorded call log, and switches to fail before the facts call, fail part-way through the description, return an objection count outside 3–5 once then correctly, return it wrongly twice, and stall past a timeout *(tests: it is test code; its own behaviour is asserted by the tests that use it)*
- [X] T015 **(moved to Phase 3, landed with T019)** Add `get_product_content_llm` to `src/catalog_ai/api/dependencies.py`, binding `AnthropicLlm` to the new port — the single wiring point, so a test substitutes with one `dependency_overrides` entry *(tests: T024 relies on exactly this override working)*

**Checkpoint**: the rules, the port, the encoder and the stand-ins exist; story work can begin.

---

## Phase 3: User Story 1 — The seller gets real draft content from photos and a note (Priority: P1) 🎯 MVP

**Goal**: a request with photos and an optional note streams the five results in the agreed order,
in Brazilian Portuguese, with the titles arriving before the description is finished.

**Independent test**: `POST /v1/product-content` with one to five photos and a note; observe
`titles` → `description`+ → `dimensions` → `objections` → `done`, with the agreed field names.

- [X] T016 [P] [US1] Write `prompts/product_content_facts.pt-BR.v1.md`: the system instruction for the first call — answer in Brazilian Portuguese, call the tool `registrar_conteudo_do_produto`, titles search-oriented and within 60/120 characters, dimensions only from the note or a reference object, 3–5 objections answered only from what is visible or written. Photo order is significant and the note may refer to a photo by position *(tests: T018's mapping tests read this file through the loader, so a missing or empty file fails the suite)*
- [X] T017 [P] [US1] Write `prompts/product_content_description.pt-BR.v1.md`: the system instruction for the second call — Brazilian Portuguese, search-oriented prose leading with the product's searchable terms, grounded only in the photos and the note, no field names and no headings *(tests: same as T016)*
- [X] T018 [US1] Implement `src/catalog_ai/infrastructure/prompts.py`: load a prompt file by name from `prompts/`, cache per process, raise a clear error when the file is missing *(tests: new `tests/unit/test_prompts.py` — a known name returns non-empty text, an unknown name raises, and the loader reads from disk only once)*
- [X] T019 [US1] Extend `src/catalog_ai/infrastructure/anthropic_llm.py`: an `AsyncAnthropic` client built lazily and with `max_retries=0`; `draft_product_facts` sending the photos as base64 `image` blocks in received order before the text block, the strict tool from `contracts/facts-tool-schema.md`, `tool_choice` left at `auto`, reading the tool input **only** when `stop_reason == "tool_use"` and raising `ProviderFailure` on any other stop; `stream_description` yielding `text_stream` chunks; and the Portuguese→domain field mapping *(tests: `tests/integration/test_anthropic_product_content.py` against a stubbed SDK client — the mapping produces the right domain shapes, `schema_enforcement_failed`/`refusal`/`max_tokens`/no-tool-call each raise `ProviderFailure`, photo order is preserved, and no sampling parameter is sent)*
- [X] T020 [US1] Write failing unit tests for the use case in `tests/unit/test_generate_product_content.py` with `FakeProductContentLlm`: the yielded event names equal `RESULT_EVENT_ORDER`; at least one `description` event precedes `dimensions`; `titles` is yielded before the description stream is consumed; `done` is yielded exactly once and last; joining the chunks reproduces the description; an absent and an empty note produce the same call
- [X] T021 [US1] Implement `generate_product_content` in `src/catalog_ai/application/use_cases/generate_product_content.py` as an async generator of `(EventName, EventPayload)`: facts call → `fit_titles` → yield `titles` → stream chunks as `description` → yield `dimensions`, `objections`, `done`. It imports only `domain` and the port *(tests: T020; FR-002, FR-004, FR-005, FR-006, FR-007)*
- [X] T022 [US1] Implement `POST /v1/product-content` in `src/catalog_ai/api/routers/product_content.py`: `photos: list[UploadFile]`, `note: str | None = Form(None)` collapsed to `""`, `validate_photos` on the read bytes, then **pull the first event** from the use case before returning a `StreamingResponse` with `media_type="text/event-stream"`, `Cache-Control: no-cache` and `X-Accel-Buffering: no`, re-emitting the held first event then draining the rest *(tests: T023, T024; FR-001, FR-002)*
- [X] T023 [US1] Register the router in `src/catalog_ai/api/app.py` *(tests: a new case in `tests/integration/test_product_content_endpoint.py` asserts the route is mounted at `/v1/product-content` and that `GET /health` and the CORS behaviour are unaffected)*
- [X] T024 [US1] Write the happy-path integration test in `tests/integration/test_product_content_endpoint.py` using `httpx.AsyncClient(transport=ASGITransport(...))` and `dependency_overrides[get_product_content_llm] = FakeProductContentLlm(...)`: status 200, `content-type: text/event-stream`, the five events in order with the agreed field names, and `done` last
- [X] T025 [P] [US1] Write the end-to-end test for this story in `tests/e2e/test_product_content.py`: one photo with no note, and five photos with a note naming the second — both stream the full result through the HTTP API, and the fake records the photos in the order they were sent

**Checkpoint**: the seller gets content. This alone is the MVP.

---

## Phase 4: User Story 2 — Content the seller can trust and a buyer can find (Priority: P1)

**Goal**: measurements are never invented, objection answers are grounded, titles obey their limits,
and titles and description lead with searchable terms.

**Independent test**: run the three dimension cases (note states the size, tape measure visible, no
basis at all) and check the source each time; separately check both titles against their limits.

- [ ] T026 [P] [US2] Write failing unit tests for the dimension rules in `tests/unit/test_generate_product_content.py`: facts carrying a stated size yield `source: "prompt"` with all three measurements; a photo estimate yields `photo_estimate`; no basis yields `unknown` with all three `null`; and a partial set from the model is rejected by `Dimensions`'s own validator and surfaces as a `ProviderFailure`, never as a half-filled `dimensions` event
- [ ] T027 [P] [US2] Write failing unit tests for the objection-count rule in `tests/unit/test_generate_product_content.py`: a first answer of two objections followed by a correct one yields the correct `objections` event and records exactly two facts calls; two answers in a row outside 3–5 raise `ProviderFailure` with no `objections` and no `done`; six objections are **not** trimmed to five; a valid 3, 4 or 5 makes exactly one call
- [ ] T028 [US2] Implement the retry-once-then-fail rule for the objection count in `src/catalog_ai/application/use_cases/generate_product_content.py` *(tests: T026, T027; FR-015, FR-016, FR-012, FR-013)*
- [ ] T029 [US2] Apply `fit_titles` to the model's raw titles in the use case and confirm the `titles` event can never carry an over-long or empty title *(tests: a case in `tests/unit/test_generate_product_content.py` where the fake returns a 95-character short title and a 200-character long one, asserting the emitted event is within 60/120 and ends on a whole word; FR-010, FR-011)*
- [ ] T030 [US2] Write the end-to-end test for this story in `tests/e2e/test_product_content.py`: the three dimension cases through the HTTP API, asserting the `source` and the presence or absence of all three measurements in each
- [ ] T031 [P] [US2] Add the search-orientation and grounding instructions to both prompt files, with a worked example of a good and a bad title *(tests: no automated assertion is possible on prose quality — covered by quickstart.md steps 3–5, which is why Principle V exists; FR-008, FR-009, FR-014)*

**Checkpoint**: what comes back is publishable, not a draft to fact-check.

---

## Phase 5: User Story 3 — A request that breaks the agreement is refused plainly (Priority: P2)

**Goal**: every request-level failure is an ordinary JSON response with the agreed status and code,
sent before any event and before any stream opens.

**Independent test**: send each bad request and confirm the status, the code, the `photo_index` and
that no `event:` line appears anywhere.

- [ ] T032 [US3] Translate `RequestRejected` into the contract's JSON response in `src/catalog_ai/api/routers/product_content.py`, using `STATUS_BY_ERROR_CODE`, with `content-type: application/json` and a readable Portuguese `message` *(tests: T033; FR-018, FR-019, FR-022)*
- [ ] T033 [US3] Write the refusal integration tests in `tests/integration/test_product_content_endpoint.py`: no `photos` part → 400 `no_photo` with `photo_index` `null`; six parts → 400 `too_many_photos`; a PDF → 400 `unsupported_format` with the right index; a 6 MB photo → 413 `photo_too_large` with the right index; a PNG declared as JPEG → 400 `unsupported_format`. Every case asserts the body is JSON, that `event:` appears nowhere in it, and that the fake provider was never called
- [ ] T034 [P] [US3] Write the end-to-end test for this story in `tests/e2e/test_product_content.py`: one refusal and one acceptance at the boundary (five photos, each exactly at the size limit) through the HTTP API

**Checkpoint**: a bad request costs nothing and says why.

---

## Phase 6: User Story 4 — A failure is reported, never hidden (Priority: P2)

**Goal**: a provider failure before the stream is a 502 response; one after it is an `error` event
that ends the run; a stalled run is abandoned; nothing leaks and everything is traceable.

**Independent test**: force a provider failure before the first event and after the titles, and
confirm the two different delivery paths.

- [ ] T035 [US4] Map `ProviderFailure` to the two paths in `src/catalog_ai/api/routers/product_content.py`: raised while pulling the first event → `502` JSON with `provider_failed` and no stream; raised later → an `error` event carrying `code`, `status: 502` and the message, after which the generator stops and no `done` is sent *(tests: T036; FR-020, FR-021)*
- [ ] T036 [US4] Write the failure integration tests in `tests/integration/test_product_content_endpoint.py`: the fake failing before the facts call → 502 JSON, `content-type: application/json`, no `event:` line; the fake failing after two description chunks → 200 with `titles`, two `description` events, then `error` with `status` 502 and **no** `done` and nothing after it; and a run whose generator is exhausted without `done` is never produced by this endpoint
- [ ] T037 [US4] Enforce the two limits in `src/catalog_ai/application/use_cases/generate_product_content.py` with `asyncio.timeout`: `FIRST_RESULT_TIMEOUT_SECONDS` around the facts call and `TOTAL_RUN_TIMEOUT_SECONDS` around the whole run, both raising `ProviderFailure` *(tests: cases in `tests/unit/test_generate_product_content.py` patching both constants to a few milliseconds against the fake's stall switch — one asserts the pre-stream failure, the other the mid-stream `error` event; FR-017)*
- [ ] T038 [P] [US4] Assert that no failure message leaks provider internals — a case in `tests/integration/test_product_content_endpoint.py` where the fake raises with a provider error string containing a URL and the text `ANTHROPIC_API_KEY`, asserting neither reaches the response body on either path *(FR-022)*
- [ ] T039 [US4] Add run logging to the use case and the adapter with the standard `logging` module: photo count and total bytes, note **length** only, each call and its duration, the objection count, the dimension source, and any failure code *(tests: a `caplog` case in `tests/unit/test_generate_product_content.py` asserting a successful run logs its summary and that the note's text never appears in any record; FR-024)*
- [ ] T040 [P] [US4] Write the end-to-end test for this story in `tests/e2e/test_product_content.py`: a provider failure before the stream and one after the titles, through the HTTP API

**Checkpoint**: nothing spins forever and nothing lies about having finished.

---

## Phase 7: User Story 5 — The seller's panel runs on the real service (Priority: P3)

**Goal**: the storefront panel fills with real content locally, with the stand-in off and no change
to the panel's own code.

**Independent test**: both projects running locally, submit real photos in the product screen, watch
the panel fill — on a 375 px viewport and on a desktop one.

- [ ] T041 [US5] Verify `../voxelasduo-app/.env.local` has `NEXT_PUBLIC_CATALOG_AI_URL=http://localhost:8000`, an empty `NEXT_PUBLIC_CATALOG_AI_MOCK` and an empty `NEXT_PUBLIC_AI_PANEL_DISABLED`; set them only if they differ. At the time of planning all three already hold these values, so this is expected to be a check and not an edit *(tests: none automatable from this repository — covered by quickstart.md steps 11–14; FR-026)*
- [ ] T042 [US5] Confirm no file under `../voxelasduo-app` other than `.env.local` is modified by this feature — `git -C ../voxelasduo-app status --short` shows nothing but that file, or nothing at all *(tests: the storefront's own existing suite stays green: `cd ../voxelasduo-app && npm test`; SC-008)*
- [ ] T043 [US5] Walk quickstart.md steps 11–14 by hand, on a 375 px viewport and a desktop one, including the failure state with the service stopped *(tests: this **is** the test — Principle V)*

**Checkpoint**: the agreement held; the panel needed no change.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [ ] T044 [P] Write the single live test in `tests/live/test_product_content_live.py`: one real photo through the real API, asserting the five events arrive in order, both titles are within their limits, the objection count is 3–5 and the dimension source is one of the three. Skipped unless `RUN_LIVE_TESTS=1` *(tests: it is the test; `RUN_LIVE_TESTS=1 uv run pytest tests/live -v` passes and a bare `uv run pytest` reports it skipped)*
- [ ] T045 [P] Document the endpoint in `README.md` — the request, the event order, the failure codes, a pointer to `contracts/product-content.md`, and the `RUN_LIVE_TESTS` switch *(tests: none; prose)*
- [ ] T046 [P] Confirm `.env.example` still lists every variable this feature reads (`ANTHROPIC_API_KEY`, `CATALOG_AI_MODEL`, `CATALOG_AI_CORS_ORIGINS`) with placeholder values only, and add nothing secret *(tests: none; a placeholder file has no behaviour)*
- [ ] T047 Run the full quality gates: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest` — or `make check`. The pre-existing `tests/unit/test_contract_examples.py` and `tests/unit/test_architecture.py` must be green and **unmodified** *(tests: all of them; FR-027)*
- [ ] T048 Deliver the manual test flow from quickstart.md in the implementation report, inline, so it need not be opened (Principle V and the CLAUDE.md "How to test it manually" rule)

---

## Dependencies

```text
Phase 1 (Setup)                     T001, T002
        ↓
Phase 2 (Foundational)              T003–T015   ← blocks every story
        ↓
Phase 3 (US1, P1) 🎯 MVP            T016–T025
        ↓
Phase 4 (US2, P1)                   T026–T031   ← needs the use case from T021
Phase 5 (US3, P2)                   T032–T034   ← needs the endpoint from T022
Phase 6 (US4, P2)                   T035–T040   ← needs the endpoint from T022
        ↓
Phase 7 (US5, P3)                   T041–T043   ← needs US1–US4 working
        ↓
Phase 8 (Polish)                    T044–T048
```

Within the stories: **US2, US3 and US4 are independent of one another** and can be done in any order
or in parallel once US1 is finished. US5 depends on all of them, because it is the proof that they
work together.

Inside Phase 2, the three test-first pairs are independent: T003→T004, T005→T006 and T007→T008 can
proceed in parallel, as can T009, T010, T012→T013 and T014.

## Parallel execution examples

**Phase 2, three developers or three agents:**

```text
Track A: T003 → T004          (the title rule)
Track B: T005 → T006 → T007 → T008   (sniffing, then validation, which uses it)
Track C: T009, T010, T012 → T013, T014   (shapes, errors, encoder, fakes)
```

**Phase 3, while the adapter is being written:**

```text
Track A: T016, T017 (the two prompt files — different files, no dependency)
Track B: T020 → T021 (the use case, against the fake; needs no adapter at all)
Track C: T018 → T019 (the loader, then the adapter)
```

**After US1 is green:** T026–T031 (US2), T032–T034 (US3) and T035–T040 (US4) are three independent
tracks.

## Implementation strategy

1. **MVP first.** Phases 1–3 deliver a working endpoint that streams real content. Stop there and
   demonstrate it if you want a checkpoint.
2. **Then trust, then failure.** US2 makes the content publishable, US3 and US4 make the edges
   honest. Each is a small, reviewable increment on a working system.
3. **The panel last.** US5 changes at most one line of configuration; it exists to prove the contract
   held.
4. **Never weaken a test to make it pass** (Principle I of the review rules). If a task cannot be
   done as planned, stop and say so rather than leaving the plan quietly.

## Task count

| Phase | Tasks |
|---|---|
| 1 — Setup | 2 |
| 2 — Foundational | 13 |
| 3 — US1 (P1, MVP) | 10 |
| 4 — US2 (P1) | 6 |
| 5 — US3 (P2) | 3 |
| 6 — US4 (P2) | 6 |
| 7 — US5 (P3) | 3 |
| 8 — Polish | 5 |
| **Total** | **48** |
