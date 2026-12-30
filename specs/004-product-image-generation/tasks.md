---

description: "Task list for Product Image Generation (EDI-160)"
---

# Tasks: Product Image Generation

**Input**: Design documents from `specs/004-product-image-generation/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/product-content-v1.1.md](./contracts/product-content-v1.1.md), [quickstart.md](./quickstart.md)
**Branch**: `feat/EDI-160-product-image-generation` | **Linear**: EDI-160

**Tests**: MANDATORY (Constitution Principle II, NON-NEGOTIABLE). Every business rule gets unit tests,
every boundary-crossing use case gets an integration test, and every user story gets at least one
end-to-end test through the HTTP API with `httpx` — Playwright in `../voxelasduo-app` where a UI is part
of the story. Plain Pydantic models and straight data mapping get no tests of their own.

**No live model** is called by anything under `tests/unit`, `tests/integration` or `tests/e2e`. Live
checks live in `tests/live/` and are excluded from the default run.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel — different files, no dependency on an unfinished task
- **[Story]**: which user story the task serves

## Path Conventions

- **Service**: `src/catalog_ai/{domain,application,infrastructure,api}`, `prompts/`, `tests/{unit,integration,e2e,live}`
- **Storefront**: `../voxelasduo-app/{components/admin,lib/conteudoProduto,e2e}`

---

## Phase A: Foundation (Blocking Prerequisites)

**Purpose**: everything the images need before a single provider call is possible. No behaviour change
is visible at the end of this phase, and every task here is testable without a provider.

**⚠️ Blocks every user story below.**

- [X] T001 Add `google-genai` and `Pillow` to `[project].dependencies` in `pyproject.toml` with the justification comment from research.md §1 and §3, then run `uv sync` and commit the updated `uv.lock`
- [X] T002 [P] Add `gemini_api_key` (`GEMINI_API_KEY`, `SecretStr | None`), `image_model` (`CATALOG_AI_IMAGE_MODEL`, default `gemini-2.5-flash-image`) and `image_concurrency` (`CATALOG_AI_IMAGE_CONCURRENCY`, default 3) to `Settings` in `src/catalog_ai/infrastructure/settings.py`, plus an `image_provider_configured` property mirroring the existing `provider_credential_configured`
  - **Tests**: extend `tests/unit/test_settings.py` — defaults when nothing is set, each variable read from the environment, `image_provider_configured` true only with a non-empty key, and the secret never appearing in `repr()`
- [X] T003 [P] Write `prompts/product_image_scene.pt-BR.v1.md`: the scene instruction, in Brazilian Portuguese, stating that the product's colour, shape, structure and proportions must not change, that only the surroundings may change, that the product must be centred with a clear margin on the canvas, that an instruction to alter the product itself must be ignored, and that each image in a set must use a different scene
- [X] T004 [P] Write `prompts/product_image_measure.pt-BR.v1.md`: produce one clean photograph of the product centred on a plain light background with a generous margin, suitable for dimension lines to be drawn over, with no text, no ruler, no tape measure and no object placed for scale
- [X] T005 Extend `src/catalog_ai/infrastructure/prompts.py` to load the two new prompt files
  - **Tests**: extend `tests/unit/test_prompts.py` — both files load, are non-empty, and the loader fails loudly on a missing file
- [X] T006 Create `src/catalog_ai/domain/product_image.py` with the constants and entities from data-model.md: `ImageKind`, `GeneratedImage`, `ImageRequest`, `GenerationParts`, `ImageSummary`, `MeasurementOverlay`, and every constant in the constants table
  - **Tests**: new `tests/unit/test_product_image_rules.py` — `GeneratedImage` rejects a non-JPEG media type, rejects empty bytes, accepts exactly `MAX_IMAGE_BYTES` and rejects one byte more; `ImageSummary` rejects `delivered > requested + 1`
- [X] T007 Add the pure rule functions to `src/catalog_ai/domain/product_image.py`: `resolve_scene_count`, `resolve_parts`, `overlay_for`, `fits_byte_ceiling`, `image_budget_seconds`, `warns_about_marketplace_limit`
  - **Tests**: in `tests/unit/test_product_image_rules.py` — `resolve_scene_count` for `None`/2/3/9/10 (2 and 10 raising `RequestRejected` with `invalid_image_count`); `resolve_parts` for all-absent, one-on and all-off (all-off raising `nothing_requested`); `overlay_for` for each `DimensionSource`, returning `None` only for `unknown`; `fits_byte_ceiling` at the boundary; `image_budget_seconds(3) == 165` and `(9) == 405`; `warns_about_marketplace_limit` at 6 and 7
- [X] T008 Extend `src/catalog_ai/domain/product_content.py`: add `IMAGE` and `IMAGE_SUMMARY` to `EventName`, add `INVALID_IMAGE_COUNT`, `NOTHING_REQUESTED` and `IMAGE_PROVIDER_FAILED` to `ErrorCode`, extend `STATUS_BY_ERROR_CODE` and `PAYLOAD_BY_EVENT`, and add `FULL_RESULT_EVENT_ORDER` while leaving `RESULT_EVENT_ORDER` exactly as it is
  - **Tests**: extend `tests/unit/test_product_content_rules.py` — every `ErrorCode` has a status, `RESULT_EVENT_ORDER` is unchanged, and `FULL_RESULT_EVENT_ORDER` puts the image events between `objections` and `done`
- [X] T009 Add `ProductImageLlmPort` as a `runtime_checkable` `typing.Protocol` to `src/catalog_ai/application/ports.py`, with one operation taking the photos, the scene instruction, the kind and the index, and returning raw provider image bytes; document why it is a third protocol rather than a method on an existing one
  - **Tests**: extend `tests/unit/test_architecture.py` — `ports.py` still imports only `domain` and `typing`, and the new domain module imports neither FastAPI nor any SDK
- [X] T010 [P] Extend `tests/fakes.py` with `FakeProductImageLlm`, returning a tiny real PNG built in-process with Pillow, plus switches to make a given index fail, time out, or return undecodable bytes

**Checkpoint**: `make check` green. Nothing new is reachable over HTTP yet.

---

## Phase B: User Story 1 — Publishable photographs of the real product (Priority: P1) 🎯 MVP

**Goal**: a request asking for images gets back three square JPEGs under 1 MB in which the real product
is unchanged and only the surroundings differ.

**Independent Test**: `POST /v1/product-content` with one photo and images on returns three `image`
events whose decoded payloads are square, under 1 MB, and show the uploaded product.

- [X] T011 [US1] Create `src/catalog_ai/infrastructure/image_pipeline.py` — the only module that imports Pillow: decode provider bytes, centre-crop to square, resize to `OUTPUT_EDGE_PX`, and encode JPEG stepping down `JPEG_QUALITY_LADDER` until the bytes fit `MAX_IMAGE_BYTES`, returning `None` when even the lowest quality does not fit
  - **Tests**: new `tests/unit/test_image_pipeline.py` — a wide image is centre-cropped to square; a small image is scaled up to 1200×1200; output is always JPEG; a deliberately noisy large image still lands under 1 MB; undecodable bytes raise the adapter's failure rather than crashing; the returned bytes satisfy `GeneratedImage`
- [X] T012 [US1] Create `src/catalog_ai/infrastructure/gemini_images.py` — the only module that imports `google-genai`: build the request from the photos and the scene prompt, pass `response_modalities` with an image and `ImageConfig(aspect_ratio="1:1")`, read the returned image part, and raise `ProviderFailure` with `image_provider_failed` on an error, an empty answer or an unreadable part
  - **Tests**: new `tests/integration/test_gemini_images.py` against a stubbed SDK client — the prompt file's text reaches the request, the model id comes from settings and never from a literal, every photo is attached in order, an SDK error becomes `ProviderFailure`, and a response with no image part becomes `ProviderFailure`
- [X] T013 [US1] Create `src/catalog_ai/application/use_cases/generate_product_images.py`: generate `scene_count` images concurrently under an `asyncio.Semaphore` sized from settings, each call wrapped in `PER_IMAGE_TIMEOUT_SECONDS`, yielding each `GeneratedImage` as it completes
  - **Tests**: new `tests/integration/test_generate_product_images.py` with `FakeProductImageLlm` — three images are produced for a default request; images are yielded as they complete rather than in request order; the semaphore bound is respected; a per-image timeout fails only that image
- [X] T014 [US1] Add `GeneratedImageEvent` to `src/catalog_ai/api/schemas.py` with `kind`, `position`, `media_type` and `data_base64`, and the mapping from a domain `GeneratedImage` — the only place base64 appears
  - **Tests**: extend `tests/unit/test_sse.py` — an image event renders as a single well-formed SSE frame whose `data` is one line of valid JSON, and the base64 round-trips back to the original bytes
- [X] T015 [US1] Extend `src/catalog_ai/application/use_cases/generate_product_content.py` to splice the image events in after `objections` and before `done`, taking the image use case as a second collaborator
  - **Tests**: extend `tests/unit/test_generate_product_content.py` — the five text events keep their order and the image events sit between `objections` and `done`
- [X] T016 [US1] Extend `src/catalog_ai/api/routers/product_content.py` to pass the images through, keeping the existing "pull the first event to decide the status line" design intact
- [X] T017 [US1] Merge `specs/004-product-image-generation/contracts/product-content-v1.1.md` into `contracts/product-content.md`, bumping its header to version 1.1, adding the request parts, the two events, the three codes, the time limits and the three examples, and changing nothing about the five text results
  - **Tests**: extend `tests/unit/test_contract_examples.py` to parse the new example streams in the contract and validate each event's data against `PAYLOAD_BY_EVENT`, so the prose and the models cannot drift
- [X] T018 [US1] Write `tests/e2e/test_product_images.py::test_scene_images_for_a_photo` — one photo, images on, text off: three `image` events arrive, each decodes to a square JPEG under 1 MB, `image_summary` reports three of three, and `done` closes the run
- [X] T019 [P] [US1] Write `scripts/extract_images.py` — a small standalone helper that reads a saved SSE dump and writes each `image` event to `<outdir>/<position>-<kind>.jpg`, used by quickstart.md step 3
  - **Tests**: new `tests/unit/test_extract_images.py` — a dump with two image events yields two correctly named files with the right bytes, and a dump with none yields nothing and exits cleanly

**Checkpoint**: the MVP. A seller can get three faithful photographs. `make check` green.

---

## Phase C: User Story 2 — The seller decides what the run produces (Priority: P1)

**Goal**: images, text and objections are independent; a switched-off part produces nothing and loses
nothing.

**Independent Test**: switch each part off in turn and confirm only the remaining parts produce events.

- [X] T020 [US2] Add `generate_images`, `generate_text` and `generate_objections` form fields to `src/catalog_ai/api/routers/product_content.py`, all defaulting to absent-means-true, parsed through `resolve_parts` so all-off is refused as `nothing_requested` before any provider call
  - **Tests**: extend `tests/integration/test_product_content_endpoint.py` — absent switches behave exactly as before this feature; all three false returns `400 nothing_requested` as JSON with no provider call made
- [X] T021 [US2] Extend `generate_product_content` to honour `GenerationParts`: skip the facts call entirely when neither text nor objections is wanted, skip the description stream when text is off, and skip the image work when images are off
  - **Tests**: extend `tests/unit/test_generate_product_content.py` — with text off no `titles` and no `description` are yielded and the facts call still runs for the objections; with both text and objections off no text provider call is made at all; with images off the image port is never touched
- [X] T022 [US2] Write `tests/e2e/test_product_images.py::test_each_part_can_be_switched_off` — three requests (images off, text off, objections off) each producing only the expected events, plus one asserting that a request sending no switches at all still produces exactly the version 1.0 event sequence

**Checkpoint**: every combination of switches behaves. `make check` green.

---

## Phase D: User Story 3 — Apply the chosen photographs in one click (Priority: P1)

**Goal**: the panel shows the images pre-selected, the selection can never be empty, and applying saves
the selected images to the product alongside the text.

**Independent Test**: generate, press apply without touching anything, and find every image attached to
the product.

- [X] T023 [P] [US3] Extend `../voxelasduo-app/lib/conteudoProduto/tipos.ts` with the `image` and `image_summary` event types, mirroring the contract's field names exactly
- [X] T024 [US3] Extend `../voxelasduo-app/lib/conteudoProduto/sse.ts` and `cliente.ts` to read the new events and ignore unknown ones rather than failing the run
  - **Tests**: extend the existing client tests — an image event is parsed into its typed shape, an unknown event is ignored, and a stream ending without `done` is still a failure
- [X] T025 [P] [US3] Create `../voxelasduo-app/lib/conteudoProduto/selecaoImagens.ts`: the selection rule — every arriving image starts selected, unselecting is allowed while more than one remains, and the last selected image cannot be unselected
  - **Tests**: new unit tests beside it — all images start selected; unselecting down to one works; unselecting the last one is refused and reports why; images arriving later are also selected
- [X] T026 [US3] Extend `../voxelasduo-app/lib/conteudoProduto/clienteFalso.ts` to emit fake image events, so the panel still demonstrates offline
- [X] T027 [US3] Add the image gallery to `../voxelasduo-app/components/admin/PainelConteudoIA.tsx`: each image shown as it arrives with a selection control, ordered by `position`, with the short-set message from `image_summary` when fewer arrived than were asked for
- [X] T028 [US3] Extend `../voxelasduo-app/lib/conteudoProduto/aplicarAoFormulario.ts` and the panel's apply handler to upload each selected image through the existing `/api/produtos/upload` route and append the returned URLs to the product's `fotos`, leaving the existing photographs and their order untouched
  - **Tests**: extend the existing `aplicarAoFormulario` tests — selected images are appended after existing photographs, the existing order is preserved, unselected images are not uploaded, and a text-only run changes no photograph
- [X] T028a [US3] Correct the measurements message in `../voxelasduo-app/components/admin/PainelConteudoIA.tsx` so a partially known size is shown rather than reported as nothing: today the panel says "não foi possível estabelecer as medidas pelas fotos nem pela observação" on the same screen where the description it just wrote states the height the seller typed
  - **Depends on**: T033a, which is what makes a partial size reportable at all. Both were pulled forward out of Phase E and done together on 2026-12-29, since T033a alone would have made the panel render `null × null × 20 cm`
  - **Tests**: Playwright — a stream carrying a height alone shows that height and no "não foi possível" message; a stream with `source="unknown"` and three nulls still shows it
- [X] T029 [US3] Write Playwright coverage in `../voxelasduo-app/e2e/` for the story: generate against a stubbed stream, assert every image is selected, press apply once and assert the photographs and the text landed with no error message shown; assert the last image cannot be unselected; run the same flow at a 390×844 viewport for FR-037
- [X] T030 [US3] Write `tests/e2e/test_product_images.py::test_images_and_text_in_one_run` — a single run with everything on produces the text and the images in the agreed order, which is the service-side half of the one-click flow

**Checkpoint**: a seller can go from photos to a published product. `make check` green and Playwright
green.

---

## Phase E: User Stories 4 and 5 — More photographs, and the measurement image (Priority: P2)

**Goal**: the three-to-nine choice with its refusal and its marketplace warning, and a measurement image
that appears only when the size is real.

**Independent Test (US4)**: ask for five, get five. Ask for two or twelve, get a plain refusal.
**Independent Test (US5)**: run once with a stated size and get a measurement image; run once with no
size anywhere and get none.

- [X] T031 [US4] Add the `image_count` form field to `src/catalog_ai/api/routers/product_content.py`, resolved through `resolve_scene_count` so an out-of-range value is refused as `invalid_image_count` before any provider call
  - **Tests**: extend `tests/integration/test_product_content_endpoint.py` — 2 and 12 return `400 invalid_image_count` with the allowed range named in Portuguese and no provider call; 5 is accepted; absent yields 3
- [X] T032 [US4] Add the count control to `../voxelasduo-app/components/admin/PainelConteudoIA.tsx`, preselected at 3, bounded 3–9, with the Mercado Livre six-photograph warning above 6
  - **Tests**: Playwright — the control defaults to 3, the warning appears at 7 and 8 and does not block generating, and no value outside 3–9 can be submitted
- [X] T033 [US4] Write `tests/e2e/test_product_images.py::test_requested_count_is_honoured` — a request for five scene images yields exactly five and `image_summary` reports five requested
- [X] T033a [US5] Relax the all-or-nothing rule in `Dimensions` (`src/catalog_ai/domain/product_content.py`) so a source other than `unknown` carries **at least one** measurement rather than all three, with `unknown` still meaning all three are null, and update `prompts/product_content_facts.pt-BR.v1.md` to report the dimensions it established instead of falling back to `unknown` when one is missing
  - **Why**: found on 2026-12-29 — a live note of "este produto tem 20cm de altura" returned `source="unknown"` while the description used the 20 cm, so no measurement image could ever be produced for the commonest kind of note. See the 2026-12-29 clarification in spec.md
  - **Also**: amend `contracts/product-content.md` § 2.4, which states the all-or-nothing rule in so many words ("if only part of the size is known, `source` is `unknown` and all three are `null`"). A receiver may currently assume three-or-none, so this is a change they can see and the version note must say so
  - **Tests**: extend `tests/unit/test_product_content_rules.py` — a height alone is accepted with the other two null; `unknown` with any measurement present is still refused; nothing is estimated to fill the gap. Extend `tests/unit/test_prompts.py` for the instruction's wording, and `tests/unit/test_contract_examples.py` for the amended § 2.4
- [X] T033b [US5] Make `overlay_for` and `MeasurementOverlay` carry only the dimensions that were established, so an absent one produces no label rather than an empty one (FR-021, FR-041)
  - **Tests**: extend `tests/unit/test_product_image_rules.py` — a height-only size yields an overlay with the height label and no others; an all-null size still yields `None`; a label is never produced for a null measurement
- [X] T034 [US5] Add `draw_measurement_overlay` to `src/catalog_ai/infrastructure/image_pipeline.py`: draw a dimension line with its centimetre figure for **each established** dimension at the fixed insets from research.md §4, drawing none for a dimension that is absent, over the clean photograph, before the JPEG encoding step
  - **Tests**: extend `tests/unit/test_image_pipeline.py` — the exact label strings come from `MeasurementOverlay` and not from any model output; a 20 × 15 × 10 overlay draws `20 cm`, `15 cm` and `10 cm`; a height-only overlay draws `20 cm` alone and no empty lines; the result is still square, still JPEG and still under the ceiling; the overlay is byte-identical for identical input
- [X] T035 [US5] Extend `generate_product_images` to produce exactly one measurement image, and only when `overlay_for(dimensions)` returns an overlay, using the measurement prompt and the overlay step, positioned after the scene images and not counted against `scene_count`
  - **Tests**: extend `tests/integration/test_generate_product_images.py` — a known size yields `scene_count + 1` images with exactly one of kind `measurement`; `source="unknown"` yields no measurement image; a note and a photo estimate disagreeing yields the note's figures (FR-022)
- [X] T036 [US5] Write `tests/e2e/test_product_images.py::test_measurement_image_only_when_the_size_is_real` — a note stating the size yields a measurement image whose `image_summary` sets `measurement_included`, and the same request with no size information yields `dimensions.source == "unknown"`, no measurement image, and `measurement_included` false

**Checkpoint**: counts and measurements complete. `make check` green.

---

## Phase F: User Story 6 — A failure is reported and never costs the rest (Priority: P3)

**Goal**: time limits, one retry per image, partial delivery, the unavailable state, and Portuguese
messages.

**Independent Test**: force the image provider to fail and confirm the seller sees a clear message while
the text results stand.

- [X] T037 [US6] Add the retry to `generate_product_images`: each image is attempted exactly `IMAGE_RETRIES` times more on failure or timeout before being given up on
  - **Tests**: extend `tests/integration/test_generate_product_images.py` — an image failing once then succeeding is delivered; an image failing twice is not; the fake records exactly two attempts and no third
- [X] T038 [US6] Bound the image part of the run by `image_budget_seconds(count)` in `generate_product_images`, and emit `ImageSummary` as the closing image event whenever images were requested
  - **Tests**: extend `tests/integration/test_generate_product_images.py` with patched constants — exceeding the budget ends the image part as `image_provider_failed`; the summary reports `requested`, `delivered` and `measurement_included` correctly for a full set, a short set and an empty set
- [X] T039 [US6] Make an image failure non-fatal to the text in `generate_product_content`: an image failure after the text has been produced yields the text and then the image failure, never discarding what already arrived
  - **Tests**: extend `tests/unit/test_generate_product_content.py` — with the image port always failing, all five text events are still yielded and the run ends with the image failure rather than `done`
- [X] T040 [US6] Report image availability through the existing service-status path so the panel can hide the switch when no image provider is configured, and make the image use case refuse to start without one
  - **Tests**: extend the service-status unit tests and `tests/e2e/test_health.py` — availability is reported from configuration alone with no network call; a request asking for images with no key configured is refused plainly
- [X] T041 [US6] Write the Portuguese messages for `invalid_image_count`, `nothing_requested` and `image_provider_failed`, each naming which part of the run failed
  - **Tests**: extend `tests/unit/test_product_content_rules.py` — every new code has a non-empty Portuguese message, and no message contains a provider name, a URL, a model id or a credential
- [X] T042 [US6] Handle an image failure in the panel: `../voxelasduo-app/components/admin/PainelConteudoIA.tsx` shows the message, keeps the text results applicable, and allows generating again without a reload
  - **Tests**: Playwright — after an `image_provider_failed` error the text is still shown and still applicable, the message names the images, and the generate button is live again
- [X] T043 [US6] Write `tests/e2e/test_product_images.py::test_image_failure_keeps_the_text` — with the image port failing, the five text events arrive, an `error` event carries `image_provider_failed` with status 502, and no `done` follows it

**Checkpoint**: every failure path behaves. `make check` green.

---

## Phase G: Polish & Cross-Cutting Concerns

- [X] T044 [P] Add the per-run and per-image logging required by FR-029 and Principle III to `generate_product_images` and the Gemini adapter: the model used, the number requested, each image's outcome and duration, and the retry count — the note's length but never its text, and never a credential or image bytes
  - **Tests**: extend the use case's integration tests with `caplog` — a run logs its start and its outcome, a failure logs the reason, and no log record contains the note's text or the key
- [X] T045 [P] Extend `tests/unit/test_architecture.py` to cover the new modules: `domain/product_image.py` imports no FastAPI and no SDK; `google-genai` is imported only by `infrastructure/gemini_images.py`; Pillow only by `infrastructure/image_pipeline.py`; `application/` imports neither
- [X] T046 [P] Add `tests/live/test_product_images_live.py` behind the existing live marker: one real three-image run asserting the shape, the format and the byte ceiling of what comes back — never run in `make check`
- [X] T047 [P] Update `README.md` with the two new environment variables, what they cost, and the note that image generation is optional and the service runs without it
- [ ] T048 Run the full manual flow in [quickstart.md](./quickstart.md) end to end, on a desktop and on a phone, and record the result — Principle V; the feature is not done until this passes
- [X] T049 Run `make check` one final time, confirm `ruff`, `mypy --strict` and every test are green, and that no unit, integration or e2e test called a live model

---

## Dependencies & Execution Order

```text
Phase A (T001–T010)  ─ blocks everything
      │
      ├─► Phase B / US1 (T011–T019)  ─ the MVP, delivers value alone
      │        │
      │        ├─► Phase C / US2 (T020–T022)   ─ needs the image path to exist to switch it off
      │        ├─► Phase D / US3 (T023–T030)   ─ needs images to select and apply
      │        └─► Phase E / US4+US5 (T031–T036)
      │                 │
      └─────────────────┴─► Phase F / US6 (T037–T043) ─ needs the paths it protects
                                   │
                                   └─► Phase G (T044–T049)
```

- **Phase A is a hard gate.** No user story can begin until T001–T010 are done.
- **US1 is independently shippable.** Stopping after Phase B leaves a working, valuable feature.
- **US2, US3 and US4/US5 are independent of one another** and can be built in any order, or in parallel
  by different people, once US1 exists.
- **US6 comes last** because it hardens paths the earlier phases create.
- T048 must be the last substantive task: the manual flow exercises everything above it.

### Parallel opportunities

- **Phase A**: T002, T003, T004 and T010 are different files with no shared state — all `[P]`.
- **Phase B**: T019 (the extract helper) is independent of the pipeline and the adapter.
- **Phase D**: T023 and T025 are new or additive storefront files and can go together.
- **Phase G**: T044 through T047 touch four unrelated files.
- **Across stories**: once Phase B is done, one person can take Phase C + F (service) while another takes
  Phase D (storefront), since they barely overlap.

---

## Implementation Strategy

**MVP (Phase A + Phase B, T001–T019)**: a seller sends photos and gets three faithful, publishable
photographs back. Nineteen tasks, no storefront work, and it can be demonstrated with `curl` alone. If
the budget or the appetite runs out, this is the thing worth shipping.

**Increment 2 (Phase C + D, T020–T030)**: the switches and the panel. This is what makes it usable by a
person rather than by `curl` — after this the feature is genuinely in the seller's hands.

**Increment 3 (Phase E, T031–T036)**: more photographs and the measurement image, the two things that
make a listing competitive rather than merely complete.

**Increment 4 (Phase F + G, T037–T049)**: the failure behaviour, the logging and the manual sign-off.

**Total**: 52 tasks — 10 foundation, 9 for US1, 3 for US2, 9 for US3, 8 for US4+US5, 7 for US6, 6 polish.
T028a, T033a and T033b were added on 2026-12-29 after a live run showed a one-dimension note
reported as no size at all; see the clarification of that date in spec.md.

### Decisions taken while implementing Phase D (2026-12-29)

- **The SSE reader kept its own second list of event names**, so the service could send `image`
  and the panel would drop it in silence, with no error anywhere. `NOMES_VALIDOS` now derives
  from `ORDEM_EVENTOS`, so a seventh event cannot be added to the contract and forgotten in the
  reader. This was the second reason no photographs reached the panel, besides the switch.
- **`image_summary.delivered` counts the measurement image, `requested` does not.** Subtracting
  one from the other hides a failed scene whenever the measurement image arrives: three asked
  for, two scenes plus the measurement, `delivered: 3`, and nothing looks wrong. `avisoDeFaltantes`
  discounts the measurement image before comparing.
- **SR-2 is checked against what the run asked for**, not loosened. A run with text switched off
  may legitimately open with `dimensions` or `image`, but a run that did ask for text still fails
  if the titles never come — which is what the rule exists to catch. The reducer carries
  `pediu` for this.
- **The generated images are appended to the product's photographs, never substituted** (FR-038).
  The first photograph is the listing's cover, so entering ahead of it would change the cover
  without being asked, and the uploaded photographs are the very ones the service worked from.
- **The upload reuses `/api/produtos/upload`**, the route the product form already posts
  photographs to: same validation, same storage, one path for product photographs. The upload is
  storage, not saving the product, which is how the form has always treated photographs — FR-030
  still holds, and the Playwright test asserts it with the upload excluded.
- **The panel asks for all three parts by default.** The Playwright helper `gerarComSucesso`
  switches images off, so the text tests do not drag a gallery and an upload through every
  assertion; the image tests opt in and stub the upload route.

---

## Test Summary

| Level | Files | What they cover |
|---|---|---|
| Unit | `test_product_image_rules.py` (new), `test_image_pipeline.py` (new), `test_extract_images.py` (new), `test_product_content_rules.py`, `test_generate_product_content.py`, `test_settings.py`, `test_prompts.py`, `test_sse.py`, `test_contract_examples.py`, `test_architecture.py` | Every rule in data-model.md, the normalisation ladder, the overlay's exact figures, the new codes and messages, and the layering guard |
| Integration | `test_gemini_images.py` (new), `test_generate_product_images.py` (new), `test_product_content_endpoint.py` | The adapter against a stubbed SDK and the use case against fakes: concurrency, retry, budget, partial delivery, refusals |
| End-to-end | `test_product_images.py` (new), `test_health.py` | One test per user story over HTTP with `httpx` — US1 T018, US2 T022, US3 T030, US4 T033, US5 T036, US6 T043 |
| Playwright | `../voxelasduo-app/e2e/` | US3 (T029), US4 (T032) and US6 (T042), including the 390×844 viewport |
| Live | `test_product_images_live.py` (new) | One real run, excluded from the default suite |
