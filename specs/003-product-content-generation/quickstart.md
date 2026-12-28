# Quickstart: Real Product Content Generation

**Feature**: `specs/003-product-content-generation` | **Date**: 2026-12-28

The manual test flow Principle V requires. Run it after `/speckit.implement`; the feature is done
only once you have run it and confirmed the results.

---

## Prerequisites

1. Python 3.12+ and `uv` installed; dependencies synced:

   ```bash
   cd C:/projects/voxelasduo-api
   uv sync
   ```

2. A real Anthropic credential in `.env` at the repository root:

   ```text
   ANTHROPIC_API_KEY=sk-ant-...
   CATALOG_AI_MODEL=claude-sonnet-5-6
   CATALOG_AI_CORS_ORIGINS=http://localhost:3000
   ```

   Get the key from the Claude Console, or sign in with `ant auth login` — the SDK picks that up with
   no key in the file. If Claude Code says its own `/login` is expiring or has ended, run `/login`
   before going on, or it can switch to this sign-in without asking, which sends this conversation to
   your Console organization and bills it.

3. Test photos. Make a scratch folder and put in it:

   | File | What it is | Used by |
   |---|---|---|
   | `frente.jpg` | a real product photo, JPEG, under 5 MB | steps 3, 4 |
   | `trena.jpg` | the same product with a tape measure in shot | step 4 |
   | `grande.jpg` | any JPEG **over** 5 MB | step 7 |
   | `documento.pdf` | any PDF | step 6 |
   | `mentiroso.jpg` | a PNG **renamed** to `.jpg` | step 8 |

   Steps 3–5 cost real API tokens; steps 6–9 cost nothing, because they never reach the provider.

---

## Steps

### 1. Start the service

```bash
make dev
```

**Expect**: `Uvicorn running on http://127.0.0.1:8000`, no traceback.

### 2. Confirm the service sees its credential

```bash
curl -s http://localhost:8000/health
```

**Expect**: `200` and `"anthropic_api_key_configured": true`. If it says `false`, the `.env` was not
picked up — fix that before going further, or every step below returns 502.

### 3. The happy path, one photo, no note

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg"
```

**Expect**, in this order, with the titles appearing noticeably before the description finishes:

```text
event: titles
data: {"short":"...","long":"..."}

event: description
data: {"chunk":"..."}
   (several of these, arriving progressively)
event: dimensions
data: {"length_cm":null,"width_cm":null,"height_cm":null,"source":"unknown"}

event: objections
data: {"items":[{...},{...},{...}]}

event: done
data: {}
```

Check by eye:

- Everything is in Brazilian Portuguese.
- `short` is at most 60 characters, `long` at most 120, and neither ends mid-word.
- Both titles open with what the product *is*, not with "Incrível" or "O melhor".
- `source` is `unknown` and all three measurements are `null` — there was nothing to measure
  against. **If it invented measurements here, the feature is wrong.**
- Between three and five objections, each with an answer that only says things you can see in the
  photo.

### 4. Two photos and a note that names one of them

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  -F "photos=@trena.jpg;type=image/jpeg" \
  --form-string "note=A segunda foto tem uma trena do lado."
```

**Expect**: as above, but `source` is now `photo_estimate` and all three measurements are present and
greater than zero. The description should reflect the actual product, and the answer should show the
service understood "a segunda foto" as the second one sent.

### 5. A note that states the size

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "note=Mede 20 x 15 x 10 cm. Impresso em 3D, preto fosco."
```

**Expect**: `source` is `prompt` and the measurements match what you wrote — 20, 15 and 10, in the
contract's `length_cm` / `width_cm` / `height_cm` order. A stated size outranks any photo estimate.

### 6. Error case — a file that is not an image

```bash
curl -s -i -X POST http://localhost:8000/v1/product-content \
  -F "photos=@documento.pdf;type=application/pdf"
```

**Expect**: `HTTP/1.1 400 Bad Request`, `content-type: application/json`, body
`{"code":"unsupported_format","message":"<readable Portuguese>","photo_index":0}`. No `event:` line
anywhere — the stream never opened.

### 7. Error case — a photo over 5 MB

```bash
curl -s -i -X POST http://localhost:8000/v1/product-content \
  -F "photos=@grande.jpg;type=image/jpeg"
```

**Expect**: `413`, code `photo_too_large`, `photo_index` 0.

### 8. Error case — a photo whose label lies

```bash
curl -s -i -X POST http://localhost:8000/v1/product-content \
  -F "photos=@mentiroso.jpg;type=image/jpeg"
```

**Expect**: `400` `unsupported_format`. The request *claimed* JPEG; the bytes were PNG. This is the
one check a caller cannot talk the service out of.

### 9. Error case — no photo at all

```bash
curl -s -i -X POST http://localhost:8000/v1/product-content \
  --form-string "note=só a nota"
```

**Expect**: `400`, code `no_photo`, `photo_index` `null`.

### 10. Error case — the provider cannot be reached

Stop the service, comment out `ANTHROPIC_API_KEY` in `.env`, start it again, and repeat step 3.

**Expect**: `502` with `{"code":"provider_failed", ...}` as plain JSON, and **no** `event:` line. The
message must be readable Portuguese and must not contain the words `ANTHROPIC_API_KEY`, a key, a URL
or a traceback. Restore the key afterwards.

---

## The storefront panel, end to end

### 11. Point the panel at the real service

In `../voxelasduo-app/.env.local`, confirm:

```text
NEXT_PUBLIC_CATALOG_AI_URL=http://localhost:8000
NEXT_PUBLIC_CATALOG_AI_MOCK=
NEXT_PUBLIC_AI_PANEL_DISABLED=
```

An empty `NEXT_PUBLIC_CATALOG_AI_MOCK` means the stand-in is off. (At the time of writing these
three values are already set this way, so this step is usually a check rather than a change.)

### 12. Run both and use the panel on a phone-sized screen

With `make dev` running here, in the other repository:

```bash
cd ../voxelasduo-app
npm run dev
```

Open `http://localhost:3000`, go to the product create screen, and narrow the window to 375 px wide
(or use the device toolbar).

**Expect**: "Gerar com IA" opens a bottom sheet. Add `frente.jpg` and `trena.jpg`, type the note from
step 4, and send. The panel shows a loading state, then the two titles with their live character
counts, then the description filling in progressively, then the dimensions with their origin, then
the objections. The character counters never show a title over its limit.

### 13. The same on a desktop viewport

Widen the window past 1024 px and repeat.

**Expect**: the same panel opens at the side instead of as a bottom sheet, and fills the same way.
Dragging photos onto it works as well as the file picker.

### 14. Error case in the panel

Stop the API service (`Ctrl+C` in the `make dev` terminal) and send again from the panel.

**Expect**: the panel shows its failure state with a readable message and stops — it does not spin
forever and does not show a half-filled result as if it were finished.

---

## Automated tests

```bash
make check          # ruff, mypy --strict on src, pytest — all three, stopping at the first failure
```

or individually:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
```

**Expect**: all green, including the pre-existing `tests/unit/test_contract_examples.py` and
`tests/unit/test_architecture.py`.

The one test that talks to the real model is skipped by default. To run it:

```bash
RUN_LIVE_TESTS=1 uv run pytest tests/live -v
```

**Expect**: one test passes and costs a few cents. Without `RUN_LIVE_TESTS=1` it reports as skipped,
which is what CI sees.
