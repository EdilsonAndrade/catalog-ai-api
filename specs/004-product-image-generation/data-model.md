# Data Model: Product Image Generation

**Feature**: `specs/004-product-image-generation` | **Date**: 2026-12-29 | **Issue**: EDI-160

Phase 1 of `/speckit.plan`. The shapes this feature adds and the rules attached to them. Everything
here lives in `src/catalog_ai/domain/product_image.py` unless stated otherwise, carries no I/O and no
provider SDK, and is validated by Pydantic v2 with `extra="forbid"` — the same `_Strict` base the
existing contract models use, so a contract example with a stray key fails the test.

Field names are `snake_case`, matching the wire and mirrored in the storefront's
`lib/conteudoProduto/tipos.ts`.

---

## Constants

| Name | Value | Why a constant and not a setting |
|---|---|---|
| `MIN_SCENE_IMAGES` | `3` | A product decision about what a listing needs, like the title limits. FR-017, FR-039. |
| `MAX_SCENE_IMAGES` | `9` | The agreed ceiling, and the cost guard. FR-018. |
| `DEFAULT_SCENE_IMAGES` | `3` | What a seller who asks for nothing gets. FR-017. |
| `MARKETPLACE_PHOTO_WARNING_THRESHOLD` | `6` | Mercado Livre carries six photographs per listing; above this the panel warns. FR-032. |
| `OUTPUT_EDGE_PX` | `1200` | Square 1200×1200, matching the resolution the storefront's upload path already recommends. FR-016. |
| `MAX_IMAGE_BYTES` | `1 * 1024 * 1024` | The hard ceiling on a delivered image. FR-016, SC-003. |
| `OUTPUT_MEDIA_TYPE` | `"image/jpeg"` | FR-016. |
| `JPEG_QUALITY_LADDER` | `(90, 85, 80, 75)` | Stepped down until the bytes fit; below 75 the image is not delivered. |
| `PER_IMAGE_TIMEOUT_SECONDS` | `60` | FR-023. |
| `IMAGE_RUN_BASE_SECONDS` | `45` | FR-023: the budget is `45 + 40 × count`. |
| `IMAGE_RUN_SECONDS_PER_IMAGE` | `40` | FR-023. |
| `IMAGE_RETRIES` | `1` | One retry per image, then give up on that image. FR-025. |

The existing `FIRST_RESULT_TIMEOUT_SECONDS` (30) and `TOTAL_RUN_TIMEOUT_SECONDS` (120) are unchanged
and continue to bound the text alone (FR-023a).

---

## Entities

### `ImageKind` (StrEnum)

Which sort of picture an event carries.

| Value | Meaning |
|---|---|
| `scene` | The product in a generated environment. FR-010. |
| `measurement` | The product with its dimension lines and figures drawn over it. FR-040. |

### `GeneratedImage`

One produced picture, after normalisation. The thing the port returns and the event carries.

| Field | Type | Rule |
|---|---|---|
| `kind` | `ImageKind` | FR-004. |
| `position` | `int ≥ 0` | Its place in the set. Carried explicitly because images are emitted as they complete, not in request order. FR-004. |
| `media_type` | `str` | Always `image/jpeg`; validated, not assumed. FR-016. |
| `data` | `bytes` | The normalised image. |

**Validators**

- `media_type` must equal `OUTPUT_MEDIA_TYPE` — an image in any other format never reaches the wire.
- `len(data)` must be `> 0` and `≤ MAX_IMAGE_BYTES`. Constructing a `GeneratedImage` *is* the assertion
  that the ceiling holds, exactly as constructing a `Photo` is the assertion that an upload was valid.
  There is therefore no code path that can emit an oversized image.

### `ImageRequest`

What the seller asked for, after the API layer has parsed the request. Lives in `domain` because the
count rule is a business rule.

| Field | Type | Rule |
|---|---|---|
| `scene_count` | `int` | Between `MIN_SCENE_IMAGES` and `MAX_SCENE_IMAGES` inclusive; defaults to `DEFAULT_SCENE_IMAGES`. |
| `scene_instruction` | `str` | The part of the note that describes surroundings. `""` when the note says nothing about a scene. FR-012, FR-013. |

A `scene_count` outside the range raises `RequestRejected` with the new `invalid_image_count` code,
naming the allowed range, before any provider call (FR-018).

### `GenerationParts`

Which parts of a run to produce. The switches, as the service sees them.

| Field | Type | Default |
|---|---|---|
| `images` | `bool` | `True` |
| `text` | `bool` | `True` — the titles and the description together |
| `objections` | `bool` | `True` |

**Validator**: at least one must be true. All three false raises `RequestRejected` with
`nothing_requested` (FR-002). The defaults are what make a request that omits the switches behave
exactly as a request made before this feature existed, so the storefront's current call keeps working
unchanged.

### `ImageSummary`

The closing statement about the image part of a run.

| Field | Type | Rule |
|---|---|---|
| `requested` | `int ≥ 0` | How many scene images were asked for. |
| `delivered` | `int ≥ 0` | How many images were actually delivered, measurement image included. |
| `measurement_included` | `bool` | Whether a measurement image was among them. |

**Validator**: `delivered ≤ requested + 1` — the measurement image is the only thing that can exceed the
requested count (FR-020). Sent whenever images were asked for, so a short set is always stated rather
than silently returned (FR-025a).

### `MeasurementOverlay`

The figures to draw, derived from the run's established `Dimensions`. Pure data; the drawing happens in
`infrastructure/image_pipeline.py`.

| Field | Type | Rule |
|---|---|---|
| `width_label` | `str` | For example `"15 cm"`. |
| `height_label` | `str` | |
| `depth_label` | `str` | |

Built only by `overlay_for(dimensions)`, which returns `None` when `source` is `unknown` — making a
measurement image without an established size unrepresentable (FR-019, FR-021). The labels are
formatted from the same `Dimensions` the `dimensions` event carries, so FR-041's "must not disagree" is
structurally guaranteed rather than checked.

---

## Additions to existing shapes

### `EventName` (in `domain/product_content.py`)

Two values added. The five existing values and `RESULT_EVENT_ORDER` are untouched.

| Value | Sent | Position |
|---|---|---|
| `image` | Once per delivered image | After `objections`, before `done` |
| `image_summary` | Once, when images were requested | After the last `image`, before `done` |

`PAYLOAD_BY_EVENT` gains `image → GeneratedImageEvent` and `image_summary → ImageSummary`.

A new `FULL_RESULT_EVENT_ORDER` describes a run with images; `RESULT_EVENT_ORDER` stays as the order of
the five text results, so the existing contract-example test and any receiver that ignores the
additions keep reading the same agreement (FR-005).

### `ErrorCode` (in `domain/product_content.py`)

| Value | Status | When |
|---|---|---|
| `invalid_image_count` | 400 | Fewer than three or more than nine scene images requested. FR-018. |
| `nothing_requested` | 400 | Every part switched off. FR-002. |
| `image_provider_failed` | 502 | The image provider failed or timed out and no image could be delivered. FR-023, FR-024. |

`STATUS_BY_ERROR_CODE` gains all three. `image_provider_failed` is distinct from the existing
`provider_failed` on purpose: the panel must be able to tell the seller that the *images* failed while
the text succeeded (FR-026), which one shared code could not express.

### `GeneratedImageEvent` (API layer, `api/schemas.py`)

The wire form of a `GeneratedImage`. The only place base64 appears, because base64 is transport and the
domain holds bytes.

| Field | Type | Rule |
|---|---|---|
| `kind` | `"scene" \| "measurement"` | |
| `position` | integer ≥ 0 | |
| `media_type` | `"image/jpeg"` | |
| `data_base64` | string | The image, base64-encoded, at most ~1.37 MB of text for a 1 MB image |

---

## Rules (pure functions)

| Function | Rule | FR |
|---|---|---|
| `resolve_scene_count(asked)` | `None` → 3; 3–9 → itself; anything else → `RequestRejected(invalid_image_count)` | FR-017, FR-018 |
| `resolve_parts(images, text, objections)` | Absent → `True`; all three false → `RequestRejected(nothing_requested)` | FR-001, FR-002 |
| `overlay_for(dimensions)` | `None` when the source is `unknown`, otherwise the three labels | FR-019, FR-021 |
| `fits_byte_ceiling(data)` | `0 < len(data) ≤ MAX_IMAGE_BYTES` | FR-016 |
| `image_budget_seconds(count)` | `45 + 40 × count` | FR-023 |
| `warns_about_marketplace_limit(count)` | `count > 6` | FR-032 |

Each is a pure function over data, so each gets a unit test with its boundary cases — 2/3/9/10 for the
count, every `DimensionSource` for the overlay, exactly `MAX_IMAGE_BYTES` and one byte over for the
ceiling — and none of them needs a provider, a network or a fixture.

---

## What this model deliberately does not hold

- **No stored image.** Nothing persists an image, and no entity has an id, a URL or a path. The service
  holds bytes for the length of a run (FR-006).
- **No selection state.** Which images the seller chose lives in the panel, never on the wire: the
  service is told nothing about it, because the storefront applies the selection itself (FR-034,
  FR-035).
- **No fidelity score.** There is no field asserting that the product was preserved. The spec is explicit
  that fidelity is instructed and reviewed, not measured.
