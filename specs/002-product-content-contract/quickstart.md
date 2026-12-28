# Quickstart & Manual Test Flow: Product Content Contract and AI Content Panel

**Feature**: `specs/002-product-content-contract` | **Date**: 2026-12-28
**Purpose**: Constitution Principle V — the flow the human runs to confirm the feature is done.

Nothing in this flow needs the AI service running, a provider key, or a network call to a model.
That is the point of the item: both halves are complete and checkable before the endpoint exists.

---

## Prerequisites

| # | Requirement | Check |
|---|---|---|
| 1 | This repository on branch `feat/EDI-158-product-content-contract-and-panel` | `git branch --show-current` |
| 2 | Python toolchain installed | `uv --version` |
| 3 | Frontend repository at `../voxelasduo-app`, dependencies installed | `cd ../voxelasduo-app && npm install` |
| 4 | Playwright browsers installed (first run only) | `cd ../voxelasduo-app && npx playwright install chromium` |
| 5 | Admin login for the **manual** walk-through | Existing admin credentials, or `npm run seed:admin`. The automated suite does not need this: it generates its own admin in a throwaway database |
| 6 | Mock mode on | `NEXT_PUBLIC_CATALOG_AI_MOCK=1` in `../voxelasduo-app/.env.local` |

## Test data

Put these in `../voxelasduo-app/e2e/fixtures/` (the Playwright cases use the same files):

| File | What it is | Which rule it exercises |
|---|---|---|
| `frente.jpg` | An ordinary product photo, under 1568 px and under 5 MB | The happy path — passes through preparation untouched |
| `trena.jpg` | A photo with a tape measure in shot | The `photo_estimate` dimension origin |
| `grande.jpg` | A photo over 5 MB **and** over 1568 px on its longest side | PP-2 and PP-3 — must be scaled and re-encoded |
| `foto.heic` | A real HEIC photo from a phone | PP-1 — must be converted to JPEG |
| `quebrada.heic` | A HEIC file with corrupt payload | PP-5 — must be reported by index while the others still go |
| `documento.pdf` | Not an image at all | The local format rule (PR-3) |

Six usable images total are needed to test the sixth-photo refusal; duplicate `frente.jpg` five times
plus one more if you prefer.

---

## Part A — the contract (User Story 1)

| # | Step | Expected result |
|---|---|---|
| A1 | Open `contracts/product-content.md` in this repository | The file exists at the repository root |
| A2 | Read sections 1 and 2 | The request (1–5 photos, the three media types, the 5 MB limit, the optional note) and the five events with their fixed order are both fully described |
| A3 | Read section 2.4 | Dimensions carry `length_cm`, `width_cm`, `height_cm` and a `source` of `prompt`, `photo_estimate` or `unknown`, and the file states all three are `null` when the origin is `unknown` |
| A4 | Read section 3 | Both failure paths are described: the HTTP statuses 400, 413 and 502 before the stream opens, and the `error` event once it is open |
| A5 | Read sections 4–8 | One example request, one complete example stream, a pre-stream failure, a failure after partial output, and the unknown-dimensions case |
| A6 | Run `make test` (or `uv run pytest`) | All tests pass, including `tests/unit/test_contract_examples.py`, which parses the example streams in section 5 and 7 against the domain models |
| A7 | Change `"short"` in section 5's example to a 61-character string and re-run `make test` | The contract-example test **fails**, naming the short-title limit. Revert the change |

Step A7 is the one that proves SC-008: the examples are executable, so prose and models cannot drift
apart silently.

---

## Part B — the panel on a phone-sized screen (User Story 2)

Start the frontend: `cd ../voxelasduo-app && npm run dev`, then sign in to the admin and open
**Produtos → Novo**. Set the browser window to 375 px wide (or use device emulation).

| # | Step | Expected result |
|---|---|---|
| B1 | Find the **Gerar com IA** button on the product form | It is visible without hunting for it |
| B2 | Press it | A bottom sheet opens from the bottom of the screen |
| B3 | Add `frente.jpg` and `trena.jpg` from the file picker | Two thumbnails appear |
| B4 | Press the remove control on the first thumbnail | It disappears; the other stays |
| B5 | Add photos until six are in the panel | The sixth is refused with a readable message; the five already added are untouched |
| B6 | Remove one, leaving five | Five thumbnails |
| B7 | Tap the note field and type two lines of text | The field grows to more than one line, and the send button stays visible and tappable with the keyboard open |
| B8 | Press send | A loading state appears immediately |
| B9 | Watch the panel fill | Short title with a live `n/60` counter, long title with `n/120`, the description growing piece by piece rather than appearing all at once, the three measurements with their origin, and three to five objections each with an answer |
| B10 | Check both counters against the text | Neither title is displayed over its limit |

Then widen the window past the desktop breakpoint and repeat B2:

| # | Step | Expected result |
|---|---|---|
| B11 | Press **Gerar com IA** on a wide window | The same panel opens at the side of the screen, not as a bottom sheet |
| B12 | Drag `frente.jpg` from the desktop onto the panel | It is added exactly as from the file picker |

---

## Part C — photo preparation (User Story 3)

Keep DevTools open on the Network tab for this part.

| # | Step | Expected result |
|---|---|---|
| C1 | Add `foto.heic` and send | The request goes out; the photo part is `image/jpeg`, not HEIC |
| C2 | Add `grande.jpg` and send | The photo part is under 5 MB and its longest side is at most 1568 px |
| C3 | Inspect every photo part across C1 and C2 | Every one is `image/jpeg`, `image/png` or `image/webp` — nothing else ever left the browser |
| C4 | Add `quebrada.heic` together with `frente.jpg` and send | A readable message names the photo that could not be prepared, **and** the request still goes out carrying `frente.jpg` |
| C5 | Try to add `documento.pdf` | Refused with a readable message before anything is sent |
| C6 | Press send with no photo at all, note filled | Nothing is sent; the panel says at least one photo is needed |

---

## Part D — apply to product (User Story 4)

| # | Step | Expected result |
|---|---|---|
| D1 | Run a successful generation and wait for it to finish | **Aplicar ao produto** becomes available |
| D2 | Edit the short title inside the panel before applying | The edit holds |
| D3 | Press **Aplicar ao produto** | The form's **Nome** holds the edited short title, **Título Shopee** holds the long title, **Descrição** holds the description, and Comprimento / Largura / Altura hold the three measurements |
| D4 | Check the **Título Shopee** field's counter | It shows the character count against 120, and the field reads as optional |
| D5 | Check the product list in another tab | Nothing was saved — the product does not exist yet (or is unchanged, if editing) |
| D6 | Run a generation whose dimensions come back `unknown`, then apply | The measurement fields are left as they were rather than cleared, and the panel says the size is unknown instead of showing a number |
| D7 | Now save the product, leave the screen, and reopen it for editing | **Título Shopee** still holds the long title — it survived the save |
| D8 | Clear **Título Shopee**, save, and reopen | The product saves normally and the field is empty. In the database the product carries **no** `tituloShopee` key at all — not an empty string |
| D9 | Open a product created before this feature (any product you have not edited since) | It opens with no error, **Título Shopee** is empty, and saving it works without filling the field |
| D10 | Type 121 characters into **Título Shopee** and try to save | The save is refused with a readable message naming the Shopee limit |

Steps D8 and D9 are the ones that prove no migration happened and none is needed. If D8 leaves an
empty string in the record rather than no key, the save path is missing the `.trim() || undefined`
treatment (tasks T053, test T059).

---

## Part E — failures (User Story 5)

The fake exposes each failure as a scenario; select them from the panel's mock controls (visible only
with `NEXT_PUBLIC_CATALOG_AI_MOCK=1`).

| # | Step | Expected result |
|---|---|---|
| E1 | Run the `too_many_photos` scenario | A readable message about the number of photos |
| E2 | Run the `photo_too_large` scenario | A readable message about photo size, worded differently from E1 |
| E3 | Run the `provider_failed` scenario, pre-stream | A readable message about the generation failing, different again |
| E4 | Run the `provider_failed` scenario, mid-stream | The titles appear, then the failure message replaces the in-progress result; **Aplicar ao produto** never becomes available |
| E5 | Run the `truncated` scenario (stream ends with no `done`) | The panel reports an incomplete run rather than showing the partial result as finished |
| E6 | After any failure, change a photo or the note | Send becomes available again without closing and reopening the panel |
| E7 | Start a run and close the panel mid-stream | The run is abandoned; reopening shows no half-finished result and nothing was applied to the form |

---

## Automated tests

Run both suites. Both must be green.

**This repository:**

```bash
cd /c/projects/voxelasduo-api
make check          # ruff check + ruff format --check + mypy src + pytest
```

or individually:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

**Frontend repository:**

```bash
cd ../voxelasduo-app
npm test                      # vitest: HEIC conversion, resize, photo count,
                              # title limits, SSE parsing, apply-to-form mapping
# Pare o seu `npm run dev` antes: o Next 16 só permite um `next dev` por
# diretório, e o suíte sobe o seu próprio servidor.
npm run e2e                   # Stories 2–5 end to end, at 375 px and at desktop
                              # width, then the photo-preparation cases against
                              # a server with the fake off. Two invocations,
                              # because Next allows only one `next dev` per
                              # directory. Each one starts its own in-memory
                              # MongoDB and generates its own admin: the store's
                              # Atlas database is never touched.
```

---

## Done when

- [ ] Every step in Parts A–E produced its expected result.
- [ ] `make check` passes in this repository.
- [ ] `npm test` and `npm run e2e` pass in the frontend. (`npm run lint` is broken independently of
      this feature: Next 16 removed `next lint` and the repository has no ESLint configuration.)
- [ ] Step A7 was performed and the contract-example test did fail on the deliberate change.
- [ ] No photo other than JPEG, PNG or WebP, and none over 5 MB, was seen leaving the browser (C3).
- [ ] A product saved before this feature opens, edits and saves untouched (D9), and clearing the
      long title leaves no key behind rather than an empty string (D8).
