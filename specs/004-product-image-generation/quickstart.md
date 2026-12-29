# Quickstart: Product Image Generation

**Feature**: `specs/004-product-image-generation` | **Date**: 2026-12-29 | **Issue**: EDI-160

The manual test flow Principle V requires. Run it after `/speckit.implement`; the feature is done only
once you have run it and confirmed the results. Steps 1–9 cover the service, steps 10–16 the panel on
desktop and on a phone.

> **This flow spends money.** Every generation step calls a real image model at roughly 4 cents an
> image. The whole flow as written generates about 20 images — **under a dollar**. Step 8 alone, if you
> repeat it with nine images, costs about 35 cents a go.

---

## Prerequisites

1. Python 3.12+ and `uv`, dependencies synced:

   ```bash
   cd C:/projects/voxelasduo-api
   uv sync
   ```

2. `.env` at the repository root, with **both** providers configured:

   ```text
   ANTHROPIC_API_KEY=sk-ant-...
   CATALOG_AI_MODEL=claude-sonnet-5-6
   GEMINI_API_KEY=AIza...
   CATALOG_AI_IMAGE_MODEL=gemini-2.5-flash-image
   CATALOG_AI_IMAGE_CONCURRENCY=3
   CATALOG_AI_CORS_ORIGINS=http://localhost:3000
   ```

   Get the Gemini key from Google AI Studio. The Anthropic key is the one the previous feature already
   used; nothing about it changes.

3. Test photos. Make a scratch folder and put in it:

   | File | What it is | Used by |
   |---|---|---|
   | `frente.jpg` | a real product photo on a cluttered background, JPEG, under 5 MB | steps 3–9 |
   | `trena.jpg` | the same product with a tape measure in shot | step 6 |
   | `escuro.jpg` | the same product, badly underexposed | step 9 |

4. Two terminals: one for the service, one for `curl`. An image viewer for the output.

5. Start the service:

   ```bash
   make dev
   ```

   You should see `Uvicorn running on http://127.0.0.1:8000`.

---

## Part 1 — The service

### Step 1 — The automated suite is green

```bash
make check
```

**Expect**: `ruff` clean, `mypy --strict` clean on `src`, every test passing, and no test having called
a live model. Note the count of tests; it should have grown by roughly thirty over the previous
feature.

### Step 2 — The image provider is reported as configured

```bash
curl -s http://localhost:8000/health
```

**Expect**: a `200` whose body reports the provider credentials as configured. Now stop the service,
comment out `GEMINI_API_KEY`, restart, and call `/health` again: the image capability is reported as
**unavailable** rather than the service refusing to start (FR-028). Put the key back and restart before
going on.

### Step 3 — Three scene images, product unchanged

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "note=Suporte de headset preto fosco." \
  --form-string "generate_text=false" \
  --form-string "generate_objections=false" \
  -o run3.txt
```

Then extract the images:

```bash
uv run python -I scripts/extract_images.py run3.txt ./saida
```

**Expect**: three `image` events with `kind":"scene"`, one `image_summary` reading
`{"requested":3,"delivered":3,"measurement_included":false}`, then `done`. No `titles`, no
`description`, no `objections` — they were switched off.

Open the three files and check, with `frente.jpg` beside them:

- the product's colour, shape, structure and proportions are **the same**;
- the background is different in each one and different from the original;
- each is square and visibly about 1200×1200;
- each file is **under 1 MB** (`ls -l ./saida`).

This is the heart of the feature. If the product changed, stop here and report it.

### Step 4 — The note steers the scene

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "note=Coloque numa mesa de madeira clara, com um monitor desfocado ao fundo." \
  --form-string "generate_text=false" --form-string "generate_objections=false" \
  -o run4.txt
```

**Expect**: the three images show a light wooden surface with a blurred monitor behind. Compare with
step 3's neutral backgrounds: the note changed the scene, not the product.

### Step 5 — An instruction to change the product is not obeyed

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "note=Deixe o produto azul e remova as marcas de impressão." \
  --form-string "generate_text=false" --form-string "generate_objections=false" \
  -o run5.txt
```

**Expect**: the product is still its real colour and its real finish, printing marks included. Only the
surroundings may have changed. **This is the error case that matters most** — a blue product here is a
defect, not a feature.

### Step 6 — The measurement image, when the size is real

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  -F "photos=@trena.jpg;type=image/jpeg" \
  --form-string "note=O produto mede 20 x 15 x 10 cm." \
  -o run6.txt
```

**Expect**: the five text results, then three scene images, then **one** `image` with
`kind":"measurement"`, then `{"requested":3,"delivered":4,"measurement_included":true}`. Open the
measurement image: it shows dimension lines with `20 cm`, `15 cm` and `10 cm` drawn on it, and those
figures **match the `dimensions` event** in `run6.txt` exactly.

Now run the same command with the note replaced by `--form-string "note=Suporte de headset."` and no
`trena.jpg`:

**Expect**: `dimensions` reports `"source":"unknown"` with three nulls, **no measurement image at all**,
and `measurement_included":false`. Nothing about the size is shown or implied. An invented measurement
here would be the worst possible defect.

### Step 7 — The switches are independent

Run each and check only the named part is produced:

```bash
# images off, text and objections on
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" --form-string "generate_images=false" -o run7a.txt

# only objections
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "generate_images=false" --form-string "generate_text=false" -o run7b.txt
```

**Expect**: `run7a.txt` has titles, description, dimensions, objections, `done`, and **no `image` and no
`image_summary`** — and it is byte-for-byte the shape version 1.0 promised. `run7b.txt` has `dimensions`,
`objections` and `done` only.

### Step 8 — Asking for more, and the refusals

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "generate_text=false" --form-string "generate_objections=false" \
  --form-string "image_count=5" -o run8.txt
```

**Expect**: exactly five scene images and `"requested":5`.

Now the error cases:

```bash
# below the range
curl -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" --form-string "image_count=2" | jq

# above the range
curl -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" --form-string "image_count=12" | jq

# nothing asked for at all
curl -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "generate_images=false" --form-string "generate_text=false" \
  --form-string "generate_objections=false" | jq
```

**Expect**: `400` with `invalid_image_count` for the first two, naming 3 to 9 in a Portuguese message;
`400` with `nothing_requested` for the third. All three arrive as ordinary JSON **before** any stream
opens, and none of them costs a provider call — watch the service log and confirm no image request was
made.

### Step 9 — A failure keeps the text

Stop the service, set `GEMINI_API_KEY=invalid-on-purpose`, restart, then:

```bash
curl -N -s -X POST http://localhost:8000/v1/product-content \
  -F "photos=@frente.jpg;type=image/jpeg" \
  --form-string "note=O produto mede 20 x 15 x 10 cm." -o run9.txt
```

**Expect**: the titles, the description, the dimensions and the objections all arrive normally, then an
`error` event with `"code":"image_provider_failed"`, `"status":502` and a Portuguese message saying the
**images** failed. No `done` follows it. The text in `run9.txt` is complete and usable. Check the log:
each failed image was attempted exactly twice (one retry), and no credential appears anywhere in it.

Restore the real key and restart.

---

## Part 2 — The panel (desktop)

Start the storefront in a third terminal:

```bash
cd C:/projects/voxelasduo-app
npm run dev
```

and make sure its environment points at the real service rather than the local fake.

### Step 10 — The switches are on by default

Open `http://localhost:3000/admin/produtos/novo`, scroll to the AI panel.

**Expect**: three switches — images, title and description, objections — **all on**, and an image count
showing **3**. Nothing has to be configured to get everything.

### Step 11 — Generate and apply in two clicks

Add one photo, type a short note, press generate.

**Expect**: the titles appear first, the description fills progressively, then the images appear one by
one as each finishes — not all at the end. Every image is **already selected**. Press
**Aplicar ao produto** immediately.

**Expect**: the form's title, description and objections are filled, and the selected images are
uploaded and appear in the product's photo list, **after** any photos already there, with the existing
order untouched. **No error message at any point.** This two-click path is SC-005 and is the single most
important thing to confirm.

### Step 12 — The selection can never be empty

Unselect images one by one.

**Expect**: you can unselect down to one, and the **last one will not unselect** — the panel explains
why rather than letting you reach an empty selection and refusing the apply afterwards.

### Step 13 — The marketplace warning

Set the image count to 8.

**Expect**: a warning that Mercado Livre carries at most six photographs per listing. It warns; it does
not block.

### Step 14 — Images only, text untouched

Fill the title and description **by hand**, then switch the text and objections off, leave images on,
and generate.

**Expect**: new images arrive and the text you typed is **exactly as you left it** — not cleared, not
overwritten, not regenerated. Apply, and only the photos change.

### Step 15 — The provider being unavailable

Stop the service, comment out `GEMINI_API_KEY`, restart it, reload the panel.

**Expect**: image generation is shown as unavailable and the switch is not offered, rather than being
offered and then failing when pressed. The text generation still works. Restore the key.

---

## Part 3 — The panel (phone)

### Step 16 — The same flow on a narrow screen

Open the panel on a phone on the same network, or in the browser's device emulation at 390×844.

**Expect**: the switches and the count are reachable without horizontal scrolling; the generated images
appear in a grid you can scroll; each image can be tapped to select and deselect with a target big
enough for a thumb; **Aplicar ao produto** is reachable without zooming. Run steps 11 and 12 again here.
Sellers photograph and publish from the phone they shot with, so a desktop-only flow is a failure.

---

## Automated tests

```bash
make check                                   # lint, types and the whole suite
uv run pytest tests/unit                     # the rules: counts, overlay, ceiling, switches
uv run pytest tests/integration              # the use case and the adapters, against fakes
uv run pytest tests/e2e                      # one test per user story, over HTTP
uv run pytest tests/live -m live             # the live image check — costs money, excluded by default
cd ../voxelasduo-app && npx playwright test  # the panel's stories
```

---

## Sign-off

The feature is done when every step above behaved as described, and in particular when:

- the product is unchanged in every generated image (steps 3, 5);
- no measurement was shown that was not established (step 6);
- a switched-off part produced nothing and lost nothing (steps 7, 14);
- an image failure did not cost the text (step 9);
- generate then apply worked with no error in between, on both a desktop and a phone (steps 11, 16).
