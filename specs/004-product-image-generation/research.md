# Research: Product Image Generation

**Feature**: `specs/004-product-image-generation` | **Date**: 2026-12-29 | **Issue**: EDI-160

Phase 0 of `/speckit.plan`. Every technology choice this feature needs, with what was rejected and
why. No `NEEDS CLARIFICATION` remains in the spec; what follows resolves the *technical* unknowns the
spec deliberately left open.

---

## 1. Image provider and model

**Decision**: Google **Gemini 2.5 Flash Image**, model id `gemini-2.5-flash-image`, reached through
the official `google-genai` Python SDK, with the model id read from `CATALOG_AI_IMAGE_MODEL` and the
credential from `GEMINI_API_KEY`.

**Rationale**:

- The feature is **image editing from a reference**, not image creation. The product must survive the
  generation unchanged (FR-008) and only its surroundings may change (FR-010). Gemini 2.5 Flash Image's
  image+text editing mode is built for exactly this: an input image plus a text instruction that adds,
  removes or modifies elements around it.
- Cost: 1290 output tokens per image at $30 per million output tokens — **about $0.039 an image**.
  A default three-image run costs roughly 12 cents; the nine-image ceiling roughly 35 cents. That is
  the "good but cheaper" the issue asked for.
- It is production-ready with explicit aspect-ratio support, including 1:1, which is the shape this
  feature needs.
- Claude cannot generate images, so a second provider is unavoidable. The existing Anthropic adapter
  keeps all of the text.

**Alternatives considered**:

| Option | Rejected because |
|---|---|
| **FLUX.1 Kontext** (Black Forest Labs) | Comparable editing quality and price, but a third API surface the project has never used, with no other reason to adopt it. |
| **OpenAI `gpt-image-1-mini`** | Cheapest of the three, but weaker at keeping a real object pixel-faithful — which is the one rule this feature cannot bend. |
| **Vertex AI Imagen "Product Recontext"** | Purpose-built for exactly this job (placing a real product in new scenes) and tempting, but it requires a Google Cloud project, Vertex endpoints and service-account auth rather than a single API key. Too much operational weight for a one-developer service. Worth revisiting if fidelity disappoints. |
| **Extending the Anthropic adapter** | Claude has no image output. Not an option. |

**Risk recorded**: one developer-forum report says `ImageConfig(aspect_ratio=...)` is ignored on a
newer *preview* image model. This feature does not depend on the provider honouring it — see §3, where
every image is normalised locally anyway. The aspect ratio is still requested, as a hint that costs
nothing.

---

## 2. Reaching the provider: a second port, not a second method

**Decision**: a new `ProductImageLlmPort` in `application/ports.py` with a single operation, and a new
`infrastructure/gemini_images.py` adapter behind it. `ProductContentLlmPort` and the Anthropic adapter
are untouched.

**Rationale**: the two providers have nothing in common beyond "a model answered". Principle I wants
external services behind `typing.Protocol` ports, and the existing file already sets the precedent of
*a protocol per capability* rather than one growing protocol — `LlmPort` was deliberately left with one
method and `ProductContentLlmPort` added beside it rather than on top of it, for exactly the reason
stated in its own docstring. A third protocol follows the pattern already established.

The port speaks domain terms: `Photo` and a scene instruction in, `GeneratedImage` out. The use case
never learns that Gemini exists.

**Alternatives considered**: adding `generate_image` to `ProductContentLlmPort` — rejected because it
would force the Anthropic adapter and every text test fake to implement an operation they cannot
perform.

---

## 3. Normalising the output: square, 1200×1200, JPEG, under 1 MB

**Decision**: add **Pillow** as a dependency. Every image the provider returns is decoded, centre-cropped
to square, resized to 1200×1200 and encoded as JPEG, with the quality stepped down (90 → 85 → 80 → 75)
until the result fits under 1 MB. An image that cannot fit at quality 75 is not delivered (FR-016).

**Rationale**:

- The provider returns PNG or WebP at its own resolution. FR-016 fixes the shape, the size and the
  format of what the storefront receives, and the storefront's own upload path warns below 1200×1200.
  Something has to convert, and only an image library can.
- The 1 MB cap is a hard limit, not a target (SC-003), so it has to be *measured* after encoding rather
  than assumed. A quality ladder is the smallest thing that guarantees it.
- Resizing and re-encoding do not alter the product in the sense FR-009 forbids: they change resolution
  and compression, not colour, shape or structure. The crop is the one risk, which is why the prompt
  asks for a centred product with margin, and why the crop is centre-based and tested.
- Pillow also draws the measurement overlay (§4), so one dependency serves two requirements.

**Justification under Principle IV** (every new dependency must be justified): Pillow is the de-facto
standard image library for Python, is already an indirect dependency of nothing in this project, and
replaces code we would otherwise have to write badly. The alternative — asking the provider for the
exact bytes we need and trusting it — cannot satisfy a hard limit, as §1's aspect-ratio risk shows.

**Alternatives considered**: `pillow-simd` (faster, but a build-from-source dependency for a service
that converts at most ten images a run); shelling out to ImageMagick (an external binary to install and
version, for less control); trusting the provider's own `aspect_ratio` and format (cannot guarantee
either the shape or the byte ceiling).

---

## 4. The measurement image: generated photograph, drawn figures

**Decision**: produce the measurement image in **two steps**. The model generates a clean photograph of
the product centred on a plain background; the dimension lines and the figures in centimetres are then
drawn over it **deterministically with Pillow**, from the measurements the run already established.

**Rationale**: this is the most consequential design decision in the feature.

FR-041 says the figures on the image must be the established measurements and must not disagree with
the `dimensions` result. An image model asked to write "20 cm" on a picture may write "2O cm", "28 cm"
or nothing at all — text rendering is the known weak point of every image model, and a *wrong number on
a product photograph* is precisely the invented measurement the whole feature forbids. Drawing the
figures in code makes the guarantee absolute and, just as importantly, **unit-testable**: a test can
assert the exact string drawn without ever calling a model.

It also makes the second half of the measurement image free of provider variance: given the same clean
photograph and the same measurements, the overlay is deterministic and byte-stable.

**Alternatives considered**:

| Option | Rejected because |
|---|---|
| Ask the model to draw the lines and the numbers | Cannot guarantee the digits are right, and a wrong measurement on a listing causes returns and disputes. Untestable without a live model. |
| Ask the model to place a tape measure in shot | The tape's reading would be fiction. Directly forbidden by FR-042. |
| Render the whole measurement image in code from the source photo | The background would be the seller's kitchen table; the point is a presentable image. |

**Layout**: the generation prompt asks for the product centred with a clear margin on a plain light
background, so the overlay can place a horizontal line across the lower third, a vertical line down the
right side and a depth line at a fixed inset, without needing to detect the product's outline. The
positions are constants, the figures come from `Dimensions`, and both are tested.

---

## 5. Carrying images over the existing stream

**Decision**: new SSE event types on the existing `text/event-stream` response. One event per image,
carrying the image **base64-encoded inside the event's JSON data**, plus its kind and its position. The
service stores nothing.

**Rationale**: the storefront already consumes this stream and the panel already fills from it, so the
images arriving the same way means no second request, no polling and no storage. One event per image
lets the panel show each photograph the moment it exists rather than after all nine. Base64 inflates
1 MB to about 1.37 MB per event — acceptable for a maximum of ten images on an admin-only endpoint, and
the alternative costs far more complexity than it saves bytes.

**Alternatives considered**: a second endpoint returning multipart binary (a second round trip and a
second contract); the service writing to Vercel Blob directly (gives this service a storage credential
and leaves orphan files for unselected images — explicitly rejected in the issue); short-lived links to
images held in this service (requires storage and a cleanup rule here, for no gain).

**Ordering**: the image events are appended **after** `objections` and before `done`, so a receiver that
ignores them still sees the five agreed results in the agreed order (FR-005). The contract's existing
rule that an out-of-order event fails the run therefore stays true for the five it already names.

---

## 6. Producing several images inside the time budget

**Decision**: generate the images **concurrently** with `asyncio.gather` over a bounded semaphore
(default 3 at a time), each call wrapped in its own 60-second timeout, with the image part of the run
bounded by `45 + 40 × count` seconds.

**Rationale**: nine sequential calls at roughly 10–20 seconds each would exceed any reasonable budget.
Bounded concurrency keeps nine images inside the budget without opening nine simultaneous provider
connections. The per-image timeout is what makes the retry in FR-025 meaningful: a hung image fails on
its own rather than taking the run with it.

Events are emitted **as each image completes**, not in the order they were requested — which is why
FR-004 puts the position inside the event rather than relying on arrival order.

**Alternatives considered**: fully sequential (simple, but cannot meet the budget at nine); unbounded
concurrency (risks provider rate limits and gives the worst possible failure mode — all nine failing at
once).

---

## 7. Retry and partial delivery

**Decision**: each image gets exactly one retry on failure or timeout. After the retries, whatever
succeeded is delivered, and a final image-summary event states how many of the requested number
arrived. Zero images delivered is reported as an image failure, not as a silent empty set.

**Rationale**: FR-025 and FR-025a, and the constitution's third principle — retry once, then a clear
error. Delivering what succeeded is what FR-024 demands: an image failure must not cost the seller the
text, and by the same logic one image's failure must not cost them the other eight.

---

## 8. Which photograph the images are built from

**Decision**: the **model chooses** the clearest full view, as part of the same call that produces the
images: all the uploaded photographs go into the request, and the prompt instructs it to work from the
clearest complete view of the product and to say which index it used.

**Rationale**: "clearest full view" is a judgement about image content (is the product whole in frame,
in focus, well lit), and the model is already looking at every photograph. Scoring sharpness in code —
a Laplacian variance over each photo — would measure focus but not framing, and would need NumPy or
OpenCV for a worse answer.

**Alternatives considered**: always the first photograph (the contract makes order significant, but says
nothing about quality — a seller's first shot is often the worst); a sharpness score in code (more
dependency, less judgement); asking the model in a separate call (an extra call and an extra failure
mode for information the generation call already has).

---

## 9. Configuration

**Decision**: three new settings on the existing `Settings` model, all optional so the service still
starts and tests still run with nothing configured:

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | absent | Credential for the image provider. Absent is a valid state; image generation then reports itself unavailable (FR-028). |
| `CATALOG_AI_IMAGE_MODEL` | `gemini-2.5-flash-image` | The model id. Never written into logic (FR-038). |
| `CATALOG_AI_IMAGE_CONCURRENCY` | `3` | How many images to generate at once (§6). |

The image counts (3 default, 9 maximum) are **domain constants**, not settings — they are product
decisions, like the existing title limits and timeouts, and the same reasoning that put
`TOTAL_RUN_TIMEOUT_SECONDS` in `domain` applies (FR-039: stated in one place).

`/health` gains nothing new in shape; whether an image provider is configured is reported through the
existing service-status path so the panel can hide the switch (FR-028).

---

## 10. Testing without a live model

**Decision**: a `FakeProductImageLlm` beside the existing fakes in `tests/fakes.py`, returning a tiny
real PNG generated in-process by Pillow. Live checks stay in `tests/live/`, which is already excluded
from the default run.

**Rationale**: Principle III forbids a live model in unit and integration tests. A real but tiny PNG
means the normalisation pipeline (§3) and the overlay (§4) are exercised for real, rather than mocked
around, while costing nothing and calling nobody.

---

## Open risks

- **Fidelity is not automatically verified.** The spec says so explicitly, and SC-002 makes it a human
  review. If Gemini turns out to drift on the product itself, the fallback is Vertex Product Recontext
  (§1), which is a provider swap behind the port rather than a redesign.
- **Centre-cropping to square** can clip a product the model placed off-centre despite the prompt. The
  mitigation is in the prompt and the centred-with-margin instruction; the detection is the seller
  looking at the result before applying it.
- **Base64 over SSE** makes a nine-image run a roughly 14 MB response. Acceptable for an admin endpoint
  on a desktop or a phone on wifi; worth watching if sellers generate on mobile data.

## Sources

- [Gemini 2.5 Flash Image — Vertex AI model docs](https://cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-flash-image)
- [Introducing Gemini 2.5 Flash Image](https://developers.googleblog.com/en/introducing-gemini-25-flash-image/)
- [Gemini 2.5 Flash Image now ready for production with new aspect ratios](https://developers.googleblog.com/en/gemini-2-5-flash-image-now-ready-for-production-with-new-aspect-ratios/)
- [Image generation with Gemini — Gemini API docs](https://ai.google.dev/gemini-api/docs/image-generation)
- [Edit images with Gemini — Vertex AI docs](https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/gemini-edit-images)
- [Recontextualize product images — Vertex AI docs](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/image/recontextualize-product-images)
