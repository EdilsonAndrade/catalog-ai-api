# Contracts for this feature

**Feature**: `specs/003-product-content-generation` | **Date**: 2026-12-28

## The external contract already exists and does not change

The HTTP interface this feature implements is `contracts/product-content.md` at the repository root,
written and promoted by EDI-158. It is the authority, it is already executable (parsed and validated
by `tests/unit/test_contract_examples.py`), and the storefront already speaks it.

**This feature adds no external contract and changes no existing one.** There is deliberately no
copy of `product-content.md` here: a second copy would be a second source of truth, and the whole
point of EDI-158 was to have exactly one. Read the root file.

What this directory holds instead is the one *internal* contract this feature introduces — the shape
the model is asked to answer in — because it is the only interface in the feature that is new, is not
covered by the root contract, and has to be agreed before the prompt files and the adapter are
written.

- [`facts-tool-schema.md`](facts-tool-schema.md) — the strict tool schema for the first model call.

## Endpoint summary (from the root contract, for orientation only)

| | |
|---|---|
| Method and path | `POST /v1/product-content` |
| Request | `multipart/form-data`: 1–5 `photos` parts, optional `note` part |
| Success | `200` `text/event-stream`: `titles` → `description`+ → `dimensions` → `objections` → `done` |
| Request failures | `400` `no_photo` / `too_many_photos` / `unsupported_format`, `413` `photo_too_large` — JSON, before the stream |
| Provider failure | `502` `provider_failed` as JSON before the stream, or as an `error` event after it |

Any disagreement between this summary and `contracts/product-content.md` is a defect in this
summary.
