# Data Model: Real Product Content Generation

**Feature**: `specs/003-product-content-generation` | **Date**: 2026-12-28

Most of this model already exists. `src/catalog_ai/domain/product_content.py` was written by EDI-158
and holds every wire shape the contract defines, validated against the contract's own examples by
`tests/unit/test_contract_examples.py`. **Nothing in that file changes.** What follows lists what is
reused as-is and the few shapes this feature adds.

---

## 1. Reused unchanged (`domain/product_content.py`)

| Shape | Role in this feature |
|---|---|
| `Titles` | The `titles` event. `short` ≤ 60, `long` ≤ 120, both non-empty — enforced by the model itself, which is why an over-long title must be cut *before* one is constructed. |
| `DescriptionChunk` | One `description` event. |
| `Dimensions` | The `dimensions` event, including the validator that ties `source` to whether all three measurements are present. |
| `Objection`, `Objections` | The `objections` event; `Objections` enforces the 3–5 count. |
| `Done` | The `done` event. |
| `ProductContentError` | Both failure paths: `status` absent on the HTTP path, present in the `error` event. |
| `DimensionSource`, `ErrorCode`, `EventName`, `RESULT_EVENT_ORDER` | The vocabulary; `RESULT_EVENT_ORDER` is what the event-order unit test asserts against. |
| `STATUS_BY_ERROR_CODE` | Maps each code to 400 / 413 / 502 for both paths. |
| `SHORT_TITLE_LIMIT`, `LONG_TITLE_LIMIT`, `MIN/MAX_OBJECTIONS`, `MIN/MAX_PHOTOS`, `MAX_PHOTO_BYTES`, `ACCEPTED_PHOTO_MEDIA_TYPES` | The limits this feature enforces. |

---

## 2. New domain shapes

### `Photo` (new, `domain/product_content.py`)

One validated photo, in its received position.

| Field | Type | Rule |
|---|---|---|
| `index` | `int` | 0-based position as received. Used in failure messages. |
| `media_type` | `str` | One of `ACCEPTED_PHOTO_MEDIA_TYPES`, **as determined from the bytes**, not as declared. |
| `data` | `bytes` | The image itself, at most `MAX_PHOTO_BYTES`. |

A `Photo` only exists once it has passed validation: constructing one is the assertion that the
bytes really are an accepted image within the size limit. The adapter base64-encodes `data`; the
domain never does, because base64 is a transport concern.

### `DraftTitles` (new, `domain/product_content.py`)

What the model returned, before the limits are applied.

| Field | Type | Rule |
|---|---|---|
| `short` | `str` | Non-empty. **No maximum** — the model may overshoot, and that is not an error. |
| `long` | `str` | Non-empty. No maximum. |

This exists because `Titles` enforces the limits. Validating the model's raw answer against `Titles`
would turn "wrote a 63-character short title" into a failed run, when the agreed behaviour (FR-011)
is to cut it at the last whole word. `DraftTitles` is the before, `Titles` is the after, and
`fit_titles` is the rule between them.

### `ProductFacts` (new, `domain/product_content.py`)

Everything the first model call returns, in one shape.

| Field | Type | Rule |
|---|---|---|
| `titles` | `DraftTitles` | Untrimmed. |
| `dimensions` | `Dimensions` | Already carries the source/measurement validator. |
| `objections` | `list[Objection]` | **Not** `Objections`: the count is checked by the use case so that an out-of-range answer can be retried (FR-016) rather than raising inside parsing. |

### `DimensionSource` note

No change. The model is asked for one of the three values; `Dimensions`'s own validator rejects a
partial set, which is how FR-013 is enforced without extra code.

---

## 3. New domain rules (pure functions, `domain/product_content.py`)

### `fit_title(text: str, limit: int) -> str`

Cuts `text` to at most `limit` characters, at the last whole word that fits.

- Shorter than or equal to the limit → returned unchanged.
- Longer → cut at the last space at or before the limit, with trailing whitespace and any dangling
  punctuation stripped.
- No space inside the limit (one very long word) → a hard cut at the limit, because an empty title
  would break the contract.
- Counted in Unicode characters, so accented Portuguese counts as the seller sees it.

### `fit_titles(draft: DraftTitles) -> Titles`

Applies `fit_title` with `SHORT_TITLE_LIMIT` and `LONG_TITLE_LIMIT`, and returns the validated
`Titles`. The only way a `Titles` is built in this feature.

### `sniff_media_type(data: bytes) -> str | None`

Returns the media type the bytes actually are, or `None` for anything that is not JPEG, PNG or WebP.
Magic bytes only; no library.

### `validate_photos(parts: Sequence[tuple[str, bytes]]) -> list[Photo]`

Turns the received parts into `Photo`s, or raises `RequestRejected` with the first problem it finds,
in the contract's own order of judgement:

| Condition | Code | Status | `photo_index` |
|---|---|---|---|
| no parts at all | `no_photo` | 400 | `None` |
| more than `MAX_PHOTOS` | `too_many_photos` | 400 | `None` |
| `sniff_media_type` returns `None` | `unsupported_format` | 400 | the offending index |
| `len(data) > MAX_PHOTO_BYTES` | `photo_too_large` | 413 | the offending index |

Per-photo checks run in received order, so the index in the failure is the first bad photo.

### `RequestRejected` (new exception, `domain/product_content.py`)

Carries a `ProductContentError`. Raised by `validate_photos`, caught in the API layer and turned into
the JSON response. It exists so the rules stay pure functions rather than returning a
result-or-error union the caller might forget to check.

---

## 4. New application shapes

### `ProviderFailure` (new, `application/errors.py`)

Raised by any adapter when the model provider fails, times out, answers in a shape that cannot be
read, or — after one retry — keeps answering with an objection count outside 3–5. Always maps to
`ErrorCode.PROVIDER_FAILED` and status 502; which of the two delivery paths it takes depends only on
whether the stream had opened.

Carries a readable Portuguese message safe to show the seller and never the provider's own text, so
a provider error string cannot leak to the panel (FR-022).

### `ProductContentLlmPort` (new Protocol, `application/ports.py`)

| Operation | Signature | Raises |
|---|---|---|
| facts | `async draft_product_facts(photos: Sequence[Photo], note: str) -> ProductFacts` | `ProviderFailure` |
| description | `stream_description(photos: Sequence[Photo], note: str, titles: Titles) -> AsyncIterator[str]` | `ProviderFailure` |

`note` is `str`, with absent and empty collapsed to `""` by the API layer before the use case sees
it, as the contract says the two are equivalent.

### `ProductContentEvent` (new, `application/use_cases/generate_product_content.py`)

What the use case yields: a `tuple[EventName, EventPayload]`. The API layer turns each into SSE
bytes; the use case never formats anything.

---

## 5. Timing constants (new, `domain/product_content.py`)

| Constant | Value | Meaning |
|---|---|---|
| `FIRST_RESULT_TIMEOUT_SECONDS` | `30` | The facts call must produce titles within this, or the run is abandoned before the stream opens. |
| `TOTAL_RUN_TIMEOUT_SECONDS` | `120` | The whole run's ceiling. |

They are domain constants rather than settings because they are the product decision recorded in
FR-017, not per-environment configuration. Tests patch them to keep the suite fast.

---

## 6. What this feature does **not** add

- No persistence of any kind: no table, no document, no cache. Results are streamed and forgotten.
- No new field on the wire. The storefront's `lib/conteudoProduto/tipos.ts` keeps matching
  `contracts/product-content.md` exactly.
- No change to `Settings` beyond what already exists — `CATALOG_AI_MODEL` and `ANTHROPIC_API_KEY`
  are the only configuration this feature reads.
