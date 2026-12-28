# Data Model: Product Content Contract and Seller AI Content Panel

**Feature**: `specs/002-product-content-contract` | **Date**: 2026-12-28 | **Phase**: 1

Field names below are the wire names fixed by the contract: `snake_case` throughout (spec
Clarifications, session 2026-12-28). The frontend mirrors them in `lib/conteudoProduto/tipos.ts` and
maps to the form's Portuguese field names only in `aplicarAoFormulario.ts`.

All Python shapes live in `src/catalog_ai/domain/product_content.py` as Pydantic v2 models. None of
them perform I/O, import FastAPI or reach a provider (Principle I).

---

## Request

### `PhotoUpload` (conceptual — validated by the future endpoint, described by the contract)

| Field | Type | Rule |
|---|---|---|
| `photos` | list of files | 1 ≤ count ≤ 5. Each: media type `image/jpeg`, `image/png` or `image/webp`; size ≤ 5 MB (5 × 1024 × 1024 bytes) |
| `note` | string, optional | Free text from the seller. Absent and empty are equivalent |

**Rules:**

- **PR-1**: Zero photos → request-level failure `no_photo` (400).
- **PR-2**: More than five photos → request-level failure `too_many_photos` (400).
- **PR-3**: Any photo outside the three media types → request-level failure `unsupported_format`
  (400), naming the offending photo's index.
- **PR-4**: Any photo over 5 MB → request-level failure `photo_too_large` (413), naming the index.
- **PR-5**: Photo order is significant and preserved — the note may refer to "the second photo", so
  the index the seller sees in the panel is the index the request carries (0-based on the wire).

> This repository models these rules so the contract test can assert them, but implements no
> endpoint that enforces them. Enforcement belongs to the item that builds the endpoint. The panel
> enforces PR-1, PR-2 and PR-3 locally before sending (FR-014, FR-015, FR-027) so the seller does
> not wait on a round trip to learn their photo set is wrong.

---

## Results

Exactly five event types, always in this order (FR-003):

```text
titles → description (1..n) → dimensions → objections → done
```

### 1. `titles`

| Field | Type | Rule |
|---|---|---|
| `short` | string | 1 ≤ length ≤ 60 (Mercado Livre) |
| `long` | string | 1 ≤ length ≤ 120 (Shopee) |

- **TR-1**: Both titles are always present; neither may be empty.
- **TR-2**: Length is counted in Unicode characters, not bytes, so accented Portuguese text counts
  as the seller sees it.
- **TR-3**: A title over its limit is a contract violation. The panel never *displays* one over its
  limit (FR-018) and the counter makes the overflow visible rather than silently truncating.

### 2. `description`

| Field | Type | Rule |
|---|---|---|
| `chunk` | string | A piece of the description. May be empty only if it is not the sole chunk |

- **DR-1**: May arrive one or many times; the receiver concatenates chunks in arrival order with no
  separator inserted (FR-019).
- **DR-2**: At least one `description` event always arrives before `dimensions`.
- **DR-3**: The joined text is the description; no length limit is imposed by the contract.

### 3. `dimensions`

| Field | Type | Rule |
|---|---|---|
| `length_cm` | number or null | Centimetres, > 0 when present |
| `width_cm` | number or null | Centimetres, > 0 when present |
| `height_cm` | number or null | Centimetres, > 0 when present |
| `source` | enum | One of `prompt`, `photo_estimate`, `unknown` |

- **MR-1**: `source` is `prompt` when the measurements came from the seller's note,
  `photo_estimate` when estimated from a photo, `unknown` when no size could be established.
- **MR-2**: When `source` is `unknown`, all three measurements are `null`.
- **MR-3**: When `source` is `prompt` or `photo_estimate`, all three measurements are present and
  greater than zero. Dimensions are never partly invented to fill the shape.
- **MR-4**: Measurements are never fabricated — a value is present only if it came from the note or
  a photo estimate (FR-007).

### 4. `objections`

| Field | Type | Rule |
|---|---|---|
| `items` | list of `Objection` | 3 ≤ count ≤ 5 |

`Objection`:

| Field | Type | Rule |
|---|---|---|
| `objection` | string | Non-empty: the concern a buyer is likely to raise |
| `answer` | string | Non-empty: a short answer to that concern |

- **OR-1**: Between three and five items inclusive (FR-004).
- **OR-2**: Every item carries both an objection and its answer; neither may be empty.

### 5. `done`

Carries no fields. Its arrival is the only signal that the run finished (FR-024): a stream that ends
without `done` and without an `error` is an incomplete run, not a finished one.

---

## Failures

Two delivery paths, as clarified:

### Path A — before the stream opens (request-level)

An ordinary HTTP response with a status and a JSON body:

| Field | Type | Rule |
|---|---|---|
| `code` | enum | `no_photo`, `too_many_photos`, `unsupported_format`, `photo_too_large`, `provider_failed` |
| `message` | string | Readable, in Portuguese, safe to show the seller |
| `photo_index` | integer or null | 0-based index of the offending photo, when one photo is at fault |

| Status | Codes |
|---|---|
| 400 | `no_photo`, `too_many_photos`, `unsupported_format` |
| 413 | `photo_too_large` |
| 502 | `provider_failed` |

### Path B — after the stream has opened

An `error` event carrying the same body plus the status it would have had:

| Field | Type | Rule |
|---|---|---|
| `code` | enum | Same set as Path A |
| `status` | integer | The equivalent HTTP status (in practice 502) |
| `message` | string | Readable, safe to show |
| `photo_index` | integer or null | As above |

- **ER-1**: An `error` event terminates the run. No `done` follows it, and no further results arrive.
- **ER-2**: An `error` may arrive at any point after the stream opens, including after `titles` and
  partway through `description` (FR-005a, Story 5 scenario 4).
- **ER-3**: The panel shows one message per code, distinct across the three named failures (FR-022),
  regardless of which path delivered it.

---

## Run state

The panel's view of one send, used by the panel and asserted by the Playwright cases:

```text
idle ──send──> sending ──first result──> streaming ──done──> complete ──apply──> applied
  ▲               │                          │
  │               └──error / pre-stream──────┴──error / stream ends without done──> failed
  └───────────────── seller edits photos or note (FR-023) ───────────────────────────┘
```

| State | What the seller sees |
|---|---|
| `idle` | Photo thumbnails and the note field; send enabled only with ≥1 photo (FR-015) |
| `sending` | Loading state, from send until the first result (FR-017) |
| `streaming` | Results filling in as they arrive; description growing (FR-019) |
| `complete` | Full result; "Apply to product" available (FR-029) |
| `failed` | One readable message for the failure's code; "Apply to product" unavailable; send available again once photos or note change (FR-023, Story 5 scenario 4) |
| `applied` | Form fields filled; nothing saved (FR-030) |

- **SR-1**: `complete` is reachable only via `done`. A stream that ends otherwise goes to `failed`
  (FR-024).
- **SR-2**: Results arriving out of the fixed order send the run to `failed` — the panel does not
  attempt to reorder (FR-024).
- **SR-3**: Closing the panel during `sending` or `streaming` abandons the run; no result is applied
  (spec Edge Cases).

---

## Entity → field mapping for "Apply to product"

What `aplicarAoFormulario.ts` writes into `ProdutoForm.tsx` (research.md R-001, R-002):

| Result field | Form field | Note |
|---|---|---|
| `titles.short` | `valores.nome` | Form already enforces the same 60-character Mercado Livre limit |
| `titles.long` | `valores.tituloShopee` | **New optional field** added by this feature (R-002), limit 120 |
| joined `description.chunk` | `valores.descricao` | |
| `dimensions.length_cm` | `valores.embalagemEnvio.comprimentoCm` | Written as a string; the form's inputs are text with `inputMode="decimal"` |
| `dimensions.width_cm` | `valores.embalagemEnvio.larguraCm` | idem |
| `dimensions.height_cm` | `valores.embalagemEnvio.alturaCm` | idem |

- **AR-1**: When `source` is `unknown` the three measurement fields are left untouched rather than
  cleared — the seller's own values, if any, survive.
- **AR-2**: Applying uses the values currently shown in the panel, including the seller's edits
  (Story 4 scenario 3).
- **AR-3**: Applying writes to form state only. Nothing is persisted (FR-030).

---

## The long-title product field

Added to the frontend's product record by this feature (FR-031–FR-036, research.md R-002). It is not
part of the API contract — the contract only ever carries `titles.long` on the wire.

### `Produto.tituloShopee`

| Aspect | Value |
|---|---|
| Type | `string`, optional |
| Limit | 120 characters (`LIMITE_TITULO_SHOPEE`), counted in Unicode characters |
| Absent means | Not filled. Never an error, never coerced to `""` |
| Default | None. The key is simply not written |

**Rules:**

- **LT-1**: The field is optional at every layer — record, form, validation and save path (FR-032).
- **LT-2**: A product record without the key loads, edits and saves unchanged. No migration, no
  backfill, no rewrite of products the seller does not edit (FR-034, SC-009).
- **LT-3**: The form holds `""` for an unfilled field, and the save path converts `""` back to absent
  before writing — the same `.trim() || undefined` treatment the product routes already apply to
  `linkModelo3d` and `caminhoArquivo3mf`. Without LT-3, every save would silently write an empty
  string into every product it touched, which is a backfill by another name (research.md R-002).
- **LT-4**: Saving is refused with a readable message above 120 characters, mirroring the existing
  `LIMITE_TITULO_META` check in `lib/produtos/validation.ts` (FR-035).
- **LT-5**: A filled long title survives a save-and-reopen round trip (FR-033, SC-010).
- **LT-6**: The field is editable by hand, independently of the panel. It is a product field that the
  panel can fill, not an output of the panel (spec Edge Cases).
- **LT-7**: No other field of the product record changes (FR-036).

### Precedent followed

`MetaCatalogoProduto.titulo?` (EDI-109) is the same shape of field: optional, length-limited by a
constant, absent-means-unfilled, no migration. `fichaTecnica`, `embalagemEnvio`, `precosCanais` and
`taxasCanais` were all added the same way.

---

## Photo preparation (browser-side, no wire representation)

Not part of the contract, but a rule set with its own tests (FR-025–028, AC3):

| Rule | Behaviour |
|---|---|
| **PP-1** | HEIC/HEIF input is converted to JPEG before anything else |
| **PP-2** | Any photo whose longest side exceeds 1568 px is scaled down to that longest side, preserving aspect ratio |
| **PP-3** | Any photo still over 5 MB after scaling is re-encoded at stepped-down quality until under 5 MB |
| **PP-4** | Output media type is always one of `image/jpeg`, `image/png`, `image/webp` |
| **PP-5** | A photo that cannot be prepared is reported by index with a readable message, and the remaining prepared photos are still sent (FR-028) |
| **PP-6** | If every photo fails preparation, the run does not start and the panel says so (PR-1 locally) |
