# Feature Specification: Product Image Generation

**Feature Branch**: `feat/EDI-160-product-image-generation`
**Spec Directory**: `specs/004-product-image-generation`
**Linear Issue**: EDI-160
**Created**: 2026-12-28
**Status**: Draft
**Input**: Linear issue EDI-160 — "Generate product photos alongside the title, description and objections"

## Overview

The seller-facing panel in the storefront now produces real text: two titles, a description, the
measurements and the buyer objections, all from the photos the seller uploads and the note they
write. What it does not produce is photographs. Those still have to be staged, lit, shot and edited
by hand, one product at a time, and that is the slowest step left before a product can be published.
Products sit as drafts because nobody has had an evening to photograph them.

This feature adds images to the same panel and the same run. The seller uploads the product's real
photos, as they already do, and gets back pictures that can go straight onto the site and the
marketplace listings.

Two rules shape the whole feature, and the seller's trust — and the buyer's — depends on both:

- **The real product is never altered.** Its colour, shape, structure and proportions stay exactly as
  photographed. Everything the generation is allowed to change is *around* the product: the
  background, the surface it stands on, the surrounding scene, the lighting of that environment. A
  buyer must receive the object they saw. This rules out retouching, recolouring, reshaping, hiding
  print defects and "improving" the product in any way.
- **Nothing is invented.** The measurement image exists only when a size has genuinely been
  established — stated in the note, or read from a photo that shows the product against a reference
  object. When no size is known, no measurement image is produced, rather than one carrying a
  plausible-looking number. This is the same rule the measurements already follow in
  `contracts/product-content.md` §2.4, applied to a picture.

The seller also decides what a run produces. Images, text and objections become three independent
parts, each switchable before generating and all switched on by default. A seller who only wants
fresh photographs switches the text off; a seller who writes their own copy switches the text off
and keeps the images; a seller who wants everything changes nothing and presses the button. Nothing
is produced for a part that is switched off, and generating one part never re-runs another.

The agreement in `contracts/product-content.md` is still the authority. This feature **adds** to it —
a way to ask for images and a new result carrying them — and changes none of the five results
already agreed, none of their field names and none of their ordering rules. The storefront that
reads the contract today keeps working unchanged if it ignores the addition.

## Clarifications

### Session 2026-12-28 (settled in the issue, recorded as decided before planning)

- Q: How does the seller choose what a run produces — from the wording of the note, or from explicit
  controls? → A: Explicit controls in the panel, all switched on by default. The note guides the
  *style* of the images, never *what runs*. Reading intent out of free text was rejected as too
  fragile to test and too surprising when it guesses wrong.
- Q: How many images, and does the measurement image count toward that number? → A: Three by default,
  up to nine when the seller asks for more. The measurement image is produced **on top of** that
  number, so the promise of "at least three scene images" holds whether or not a size is known.
- Q: Which of the uploaded photos are the generated images built from? → A: The clearest full view of
  the product among them, placed in several different scenes. Not one scene per uploaded photo, and
  not blindly the first photo, whose quality cannot be assumed.
- Q: How do the generated images reach the storefront? → A: Inline in the existing result stream.
  The storefront saves only the selected ones into its own storage when the seller applies them, and
  this service stores no image and keeps no copy.
- Q: What shape and format are the generated images? → A: Square 1:1, about 1200×1200, JPEG, under
  1 MB each. Square is what both marketplaces and the storefront gallery expect, and 1200×1200 is
  exactly the resolution the storefront's own upload path recommends.

### Session 2026-12-28 (clarification round)

- Q: The agreement bounds a run at 30 seconds to the titles and 120 seconds overall, which nine images
  cannot fit inside. What bounds a run that generates images? → A: Two limits of its own. Each image
  gets 60 seconds, and the run as a whole gets a budget that grows with the number asked for — about
  45 seconds plus 40 seconds per image, so roughly 2.5 minutes for three images and 6.5 minutes for
  nine. The text keeps the 30-second and 120-second limits it already has, so a slow image generation
  never delays the titles.
- Q: What happens when only some of the requested images can be produced? → A: Each failed image is
  attempted once more; whatever succeeded is then delivered, together with a clear statement that fewer
  images arrived than were asked for. One retry and then a clear report, as the constitution's third
  principle requires. Good photographs are never discarded because a sibling failed.
- Q: How does the measurement image communicate the size? → A: Dimension lines and figures in
  centimetres drawn over a clean photograph of the product, along its width, height and depth. This is
  what buyers already see on marketplace listings and it states the measurement rather than leaving the
  buyer to infer it from a familiar object.

### Session 2026-12-29 (found while testing the panel against the running service)

A live run with the note "este produto tem 20cm de altura" returned **no** measurements at all, while
the description and an objection answer both used the 20 cm. The cause is EDI-159's rule in
`Dimensions`: a source other than `unknown` requires length, width **and** height, so a note giving one
dimension is reported as `unknown`. Under FR-019 that also means no measurement image would ever be
produced for such a note — and one dimension is the most common thing a seller writes.

- Q: What should a partially known size produce? → A: Report what is known and leave the rest null, and
  draw dimension lines only for the dimensions actually established. Nothing is invented, which is what
  the all-or-nothing rule was protecting; but a seller who typed 20 cm sees 20 cm, and a measurement
  image can be produced from a single dimension. This amends FR-019, FR-040 and FR-041 below, and
  requires relaxing the `Dimensions` validator that EDI-159 introduced.
- Q: The panel says "não foi possível estabelecer as medidas" on the same screen where the description
  it just wrote states 20 cm. When is that fixed? → A: With the panel work in Phase D (T023–T030),
  since that component is being edited there anyway. The message must reflect a partial size rather
  than treating anything short of three dimensions as nothing.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The seller gets publishable photographs of the real product (Priority: P1)

A seller uploads the photos they took of the product — on the workbench, on the kitchen table, wherever
it happened to be — and gets back three pictures of that same product standing in a clean, presentable
scene. The product in those pictures is unmistakably the one they photographed: same colour, same
shape, same layer lines, same proportions. Only its surroundings changed.

**Why this priority**: This is the feature. Everything else shapes, bounds or protects it.

**Independent Test**: Upload photos of one product with image generation on, and compare each returned
image against the source photo: the product matches in colour, shape and structure; the background does
not; the image is square, under 1 MB, and openable as a photograph.

**Acceptance Scenarios**:

1. **Given** one or more valid photos of a product and image generation switched on, **When** the
   seller generates, **Then** at least three images arrive, each at most 1 MB, each square.
2. **Given** those images, **When** they are compared with the uploaded photos, **Then** the product's
   colour, shape, structure and proportions are unchanged in every one of them, and only the
   surroundings differ between them.
3. **Given** several uploaded photos of differing quality, **When** the images are generated, **Then**
   they are built from the clearest full view of the product among them.
4. **Given** the generated images, **When** they are examined as a set, **Then** no two of them place
   the product in the same scene.

---

### User Story 2 - The seller decides what the run produces (Priority: P1)

A seller who has already written the title and description by hand wants photographs only. Another has
good photographs already and wants only the copy. The panel lets each of them switch off the parts they
do not want before generating, and a run produces nothing for a switched-off part. Pressing generate
again for one part never quietly re-runs another and never overwrites work the seller did by hand.

**Why this priority**: Without this, every run costs the seller money and time on output they did not
ask for, and re-generating photographs silently replaces copy they had already edited. It is as
critical as the images themselves.

**Independent Test**: Switch off each part in turn, generate, and confirm that only the remaining parts
produce results — observable both in what the panel shows and in the fact that the switched-off part's
previous content is untouched.

**Acceptance Scenarios**:

1. **Given** all parts switched on, **When** the seller opens the panel, **Then** images, text and
   objections are all on by default, so pressing generate immediately produces everything.
2. **Given** images switched off, **When** the seller generates, **Then** no image is produced and the
   titles, description and objections still arrive.
3. **Given** the title and description switched off, **When** the seller generates, **Then** no title
   and no description are produced and the images still arrive.
4. **Given** objections switched off, **When** the seller generates, **Then** no objections are
   produced and the other switched-on parts still arrive.
5. **Given** a completed run, **When** the seller switches everything off except images and generates
   again, **Then** new images are produced and the text already shown is left exactly as it was.
6. **Given** every part switched off, **When** the seller looks at the panel, **Then** generating is
   not offered at all, rather than starting a run that can produce nothing.

---

### User Story 3 - The seller applies the photographs they chose, in one click (Priority: P1)

The generated images appear in the panel, each one already selected. A seller who likes all of them
presses "apply to product" straight away and every image is saved to the product along with whatever
text was generated. A seller who dislikes one unselects it and applies the rest. The last selected
image cannot be unselected, so the seller can never reach a state where applying would save no
photograph and the panel has to refuse them.

**Why this priority**: Generated images that cannot reach the product are worth nothing. This story is
what turns the output into a published product.

**Independent Test**: Run a generation, press apply without touching the selection, and confirm every
image is now attached to the product; then re-run, unselect all but one, apply, and confirm only that
one was attached.

**Acceptance Scenarios**:

1. **Given** a run that produced images, **When** the panel shows them, **Then** all of them are
   selected.
2. **Given** all images selected, **When** the seller presses apply without changing anything,
   **Then** the images are saved to the product together with the generated text, and no error is
   shown.
3. **Given** several images selected, **When** the seller unselects some and presses apply, **Then**
   only the selected images are saved.
4. **Given** exactly one image still selected, **When** the seller tries to unselect it, **Then** it
   stays selected and the panel explains why, rather than allowing an empty selection and refusing the
   apply afterwards.
5. **Given** a run where images were switched off, **When** the seller presses apply, **Then** the
   generated text is applied and no photograph is added or removed.
6. **Given** a product that already has photographs, **When** the seller applies generated images,
   **Then** the new images are added to the product's existing photographs rather than replacing them,
   and the existing ones keep their order.

---

### User Story 4 - The seller asks for more than three photographs (Priority: P2)

A seller publishing a product on two marketplaces and the site wants more angles and more settings than
three. They ask for more — up to nine — and get exactly the number they asked for.

**Why this priority**: Three is enough to publish, so this extends the value rather than delivering it.
It is also where the cost of a run grows, which is a reason to keep it deliberate and bounded.

**Independent Test**: Ask for a number between three and nine, generate, and count the scene images
returned.

**Acceptance Scenarios**:

1. **Given** the seller asks for a number between three and nine, **When** they generate, **Then**
   exactly that many scene images arrive.
2. **Given** the seller asks for nothing in particular, **When** they generate, **Then** three scene
   images arrive.
3. **Given** a request for fewer than three or more than nine, **When** the service judges the request,
   **Then** it is refused plainly, naming the allowed range, before any generation begins.

---

### User Story 5 - A measurement photograph, only when the size is real (Priority: P2)

Buyers ask "how big is it?" more than anything else. When the seller's note states the size, or a photo
shows the product beside something that establishes scale, the seller also gets a picture that
communicates that size. When no size can be established, they get no such picture — because a
measurement picture carrying an invented number is worse than none at all.

**Why this priority**: It answers the most common buyer question and removes a whole class of returns,
but it depends on information that is often absent, so it cannot be the core of the feature.

**Independent Test**: Run once with a note stating the measurements and confirm the measurement image
arrives on top of the requested scene images; run again with no size information anywhere and confirm
no measurement image arrives.

**Acceptance Scenarios**:

1. **Given** a note stating the product's measurements, **When** the seller generates, **Then** one
   measurement image arrives in addition to the requested number of scene images, and it shows the
   measurements the note stated.
2. **Given** a photo showing the product against a reference object and a note that states no size,
   **When** the seller generates, **Then** one measurement image arrives showing the size established
   from that photo.
3. **Given** neither a stated size nor a reference object, **When** the seller generates, **Then** no
   measurement image arrives and nothing about the product's size is shown or implied.
4. **Given** a note stating the size **and** a photo with a reference object, **When** the measurement
   image is produced, **Then** it shows the size from the note, consistent with how the measurements
   result already resolves the same conflict.
5. **Given** a measurement image was produced, **When** it is compared with the measurements result of
   the same run, **Then** the two agree.

---

### User Story 6 - A failure is reported, and never costs the seller the rest (Priority: P3)

The image provider can be slow, overloaded or refuse a request. When that happens the seller is told
plainly, in their own language, what failed — and the parts of the run that did succeed are still
theirs to keep and apply.

**Why this priority**: It protects the value of the other stories rather than adding value of its own,
but a run that throws away a good description because a picture failed would be unacceptable in daily
use.

**Independent Test**: Force the image provider to fail and confirm the seller sees a clear message, the
text results are still shown, and the panel can be used again without reloading.

**Acceptance Scenarios**:

1. **Given** the image provider fails before any image is produced, **When** the run ends, **Then** the
   seller is told that the images failed, in Portuguese, and the text results that arrived are still
   shown and can still be applied.
2. **Given** one image of several fails, **When** the service gives up on it, **Then** it has attempted
   that image exactly once more before doing so.
3. **Given** fewer images were produced than were asked for, **When** the run ends, **Then** the images
   that succeeded are shown and the seller is told plainly how many of the requested number arrived.
4. **Given** a failure, **When** the seller fixes nothing but presses generate again, **Then** a new run
   starts normally rather than the panel staying stuck.
5. **Given** no image provider is configured at all, **When** the seller opens the panel, **Then**
   image generation is shown as unavailable rather than offered and then failing.
6. **Given** a single image exceeds 60 seconds, or the image part exceeds its overall budget, **When**
   the limit is passed, **Then** the image part ends as a failure while the text results of the same run
   are unaffected.

---

### Edge Cases

- **A generated image comes back over 1 MB.** It must be brought under the limit without altering the
  product, or not delivered at all — never delivered over the limit.
- **Mercado Livre takes at most six photographs per listing.** A seller who generates nine and applies
  them all will have more photographs on the product than that marketplace can carry; the existing
  listing flow already truncates to six in the product's order. The seller is told this when they ask
  for more than six, so the truncation is not a surprise.
- **The uploaded photos do not show the product clearly** — heavily cropped, dark, or the product is one
  of many objects in frame. The run must not invent a product it cannot see.
- **The note asks for something that would change the product** ("make it blue", "remove the stringing",
  "make it look bigger"). The scene instruction is followed only as far as it concerns the surroundings;
  an instruction to alter the product itself is not carried out.
- **The note asks for a scene that cannot be reconciled with the product** (a kitchen scene for a
  wall-mounted item). The product is still shown truthfully, on a neutral background if the scene cannot
  be honoured.
- **The seller presses generate twice quickly.** The second run must not interleave its images with the
  first run's, leaving the panel showing a mixture from two runs.
- **The seller changes the uploaded photos after images were generated.** The images on screen belong to
  the previous photos, and the panel must not present them as if they came from the new ones.
- **A photo is of a different product than the others.** The clearest full view is chosen from what was
  uploaded; the seller is responsible for uploading photos of one product, as they are today.
- **Only some of the requested images are produced.** See FR-025 and FR-025a.
- **The whole run takes much longer than a text-only run.** See FR-023 and FR-023a.
- **The established size is partial** — the note gives width and height but no depth. The measurements
  result already reports a partial size as unknown, so no measurement image is produced either.
- **The product's shape makes a dimension line ambiguous** — a round or irregular item. The figures
  still state the established measurements rather than being omitted.

## Requirements *(mandatory)*

### Functional Requirements

**The exchange**

- **FR-001**: The service MUST let a request ask for images, for the title and description, and for the
  objections independently of one another, and MUST produce nothing for a part that was not asked for.
- **FR-002**: The service MUST treat a request that asks for no part at all as a request it refuses
  plainly, before any generation begins.
- **FR-003**: The service MUST deliver each generated image as a result of its own, carrying the image
  itself, so the panel can show each picture as soon as it exists rather than after all of them.
- **FR-004**: Each image result MUST say what kind of image it is — a scene image or the measurement
  image — and MUST carry its position in the set, so the panel can present them in a stable order.
- **FR-005**: The service MUST keep the five results already agreed in `contracts/product-content.md`
  unchanged in name, shape and relative order, and MUST remain readable by a receiver that ignores the
  image results entirely.
- **FR-006**: The service MUST store no generated image and keep no copy of one after the run ends.
- **FR-007**: The agreement in `contracts/product-content.md` MUST be extended to describe the image
  request and the image results before this feature is considered done; where this specification and
  that file disagree, the file wins.

**The images**

- **FR-008**: Every generated image MUST show the product with its colour, shape, structure and
  proportions exactly as in the uploaded photographs.
- **FR-009**: The service MUST NOT retouch, recolour, reshape, resize, clean up or otherwise improve the
  product itself, including hiding visible printing defects.
- **FR-010**: The service MUST change only what surrounds the product: the background, the surface it
  rests on, the surrounding scene and the lighting of that environment.
- **FR-011**: The service MUST build the images from the clearest full view of the product among the
  uploaded photographs.
- **FR-012**: When the note describes a background, setting or scene, the generated images MUST follow
  that description.
- **FR-013**: When the note describes no scene, the product MUST be placed on a clean, neutral
  environment background.
- **FR-014**: When the note asks for a change to the product itself, the service MUST honour only the
  part of the note that concerns the surroundings, and MUST NOT alter the product.
- **FR-015**: Each scene image in a run MUST place the product in a different scene from the others.
- **FR-016**: Every delivered image MUST be square, about 1200×1200, and at most 1 MB. An image that
  cannot be brought under 1 MB without altering the product MUST NOT be delivered.
- **FR-017**: A run MUST produce three scene images by default, and the number the seller asked for when
  they asked for between three and nine.
- **FR-018**: A request for fewer than three or more than nine scene images MUST be refused plainly,
  naming the allowed range, before any generation begins.

**The measurement image**

- **FR-019**: The service MUST produce exactly one measurement image when, and only when, at least one
  of the product's dimensions has been established from the note or from a reference object visible in
  a photograph. *(Amended 2026-12-29: one established dimension is enough; it previously required a
  complete size, which a note such as "20cm de altura" never provides.)*
- **FR-020**: The measurement image MUST NOT count toward the number of scene images requested; it is
  produced in addition to them.
- **FR-021**: When no dimension at all can be established, the service MUST produce no measurement
  image, and MUST NOT show or imply a size it does not know. A dimension that was not established MUST
  be left out of the image rather than estimated to complete the set.
- **FR-022**: The size shown in the measurement image MUST agree with the measurements result of the
  same run, including its resolution of a note and a photograph disagreeing — the note wins.

**Limits and failures**

- **FR-023**: A run that produces images MUST be bounded by two limits: no single image may take longer
  than 60 seconds, and the image part of the run as a whole MUST NOT exceed 45 seconds plus 40 seconds
  for each image requested. Exceeding either limit ends the image part as a failure.
- **FR-023a**: The text results MUST keep the limits they already have — 30 seconds to the titles and
  120 seconds overall — independently of the image limits, so a slow image generation never delays the
  titles or the description.
- **FR-024**: A failure of the image generation MUST NOT discard the text results that already arrived;
  the seller MUST still be able to see and apply them.
- **FR-025**: When an individual image fails to be produced, the service MUST attempt that image once
  more before giving up on it.
- **FR-025a**: When fewer images were produced than were asked for, the service MUST deliver the ones
  that succeeded and MUST state plainly that fewer arrived than requested, naming how many. It MUST NOT
  discard produced images because others failed, and MUST NOT silently return a short set.
- **FR-026**: Every failure message shown to the seller MUST be in Portuguese and safe to show, and MUST
  say which part of the run failed.
- **FR-027**: A failed run MUST leave the panel usable: pressing generate again MUST start a new run.
- **FR-028**: When no image provider is configured, the service MUST report image generation as
  unavailable, and the panel MUST NOT offer it.
- **FR-029**: Every image generation MUST be logged with its inputs, its outcome and its errors, with no
  secrets and no personal data.

**The panel**

- **FR-030**: The panel MUST offer a switch for each part — images, title and description, objections —
  all switched on when the panel opens.
- **FR-031**: The panel MUST let the seller choose how many scene images to generate, between three and
  nine, with three preselected.
- **FR-032**: The panel MUST warn the seller, when they ask for more than six images, that Mercado
  Livre carries at most six photographs per listing.
- **FR-033**: The panel MUST show every generated image as it arrives, with all of them selected.
- **FR-034**: The panel MUST let the seller unselect images, but MUST keep at least one selected, so
  applying never has to be refused for an empty selection.
- **FR-035**: Applying MUST add the selected images to the product's photographs, keeping the
  photographs already there and their order, and MUST apply the generated text in the same action.
- **FR-036**: The panel MUST NOT present images from an earlier run as belonging to photographs the
  seller has since changed.
- **FR-037**: The panel MUST work on a phone as well as on a desktop, since sellers photograph and
  publish from the phone they shot with.

**Configuration**

- **FR-038**: The image provider and the model it uses MUST be configurable from the environment, with
  no model identifier written into the code's logic.
- **FR-039**: The default number of images, and the maximum, MUST be stated in one place rather than
  repeated across the service and the panel.

**Measurement image appearance**

- **FR-040**: The measurement image MUST show dimension lines with the figures in centimetres drawn over
  a clean photograph of the product, along each dimension that was established, so the size is stated
  rather than inferred. *(Amended 2026-12-29: previously required all three; a run knowing only the
  height draws only the height.)*
- **FR-041**: The figures drawn on the measurement image MUST be the established measurements
  themselves, unrounded beyond what fits legibly, and MUST NOT disagree with the measurements result of
  the same run. A dimension absent from that result MUST carry no line and no figure.
- **FR-042**: The measurement image MUST carry no scale reference it cannot justify — no invented
  measuring tape, ruler or everyday object placed for comparison.

### Key Entities

- **Generation request**: what the seller asked for in one run — the photographs, the note, which parts
  to produce, and how many scene images.
- **Generated image**: one produced picture — its bytes, its kind (scene or measurement), its position
  in the set, and its format.
- **Scene instruction**: the part of the seller's note that describes surroundings, as distinct from any
  part that asks for a change to the product, which is not acted on.
- **Established size**: the product's measurements together with where they came from — the note, a
  photograph, or nowhere. Already defined by the agreement; the measurement image depends on it.
- **Selection**: which of the generated images the seller chose to apply, never empty while images
  exist.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A seller can go from uploaded photographs to a product with publishable images attached
  in a single pass through the panel, without leaving it and without any image editing tool.
- **SC-002**: In a review of generated images, a person comparing each image with the source photograph
  finds the product's colour, shape and structure unchanged in at least 95% of them, and reports no
  image where the product was retouched or recoloured.
- **SC-003**: Every delivered image is square and under 1 MB, in 100% of runs — this is a limit, not a
  target, so a single breach is a defect.
- **SC-004**: A measurement image appears in every run where a size was established and in no run where
  none was, with no exceptions across the acceptance runs.
- **SC-005**: A seller who wants everything can produce and apply it with two presses: generate, then
  apply — no selection step and no error message in between.
- **SC-006**: A run with a part switched off produces nothing for that part and leaves that part's
  existing content untouched, in 100% of runs.
- **SC-007**: The time a seller spends preparing photographs for a new product drops from an evening of
  staging and editing to the length of one generation run.
- **SC-008**: A failure of image generation never costs the seller the text of the same run.

## Assumptions

- The seller uploads photographs of one product per run, as the panel already requires today.
- The photographs the seller uploads are good enough to identify the product's colour, shape and
  structure. The feature improves presentation, not photography: a photograph too dark or too cropped to
  show the product cannot yield a faithful image, and the seller judges that by looking at the result.
- Product fidelity is judged by the seller reviewing the images before applying them, and by the review
  described in SC-002. The service does not automatically verify that a generated image matches the
  source photograph; it instructs the generation to preserve the product and bounds what the generation
  is allowed to change.
- Applying images adds to the product's photographs rather than replacing them, matching what the
  product form's own upload button does today, and leaves the order of existing photographs alone.
- The square 1200×1200 output matches the resolution the storefront's existing upload path already
  recommends, so applied images raise no resolution warning.
- The storefront keeps owning storage. This service never writes to it and never holds a credential for
  it; images reach storage only when the seller applies them.
- Cost is bounded by the nine-image ceiling and by the seller choosing the number deliberately. No
  per-day or per-seller spending cap is part of this feature.
- The generated images carry no watermark, no brand mark and no text other than what a measurement
  image needs to show a size.
- All seller-facing text, including every failure message, is in Brazilian Portuguese, as the rest of
  the panel already is.

## Out of Scope

- Retouching or improving the product itself — no colour correction, no fixing printing defects, no
  reshaping, no removing parts.
- Generating images with no uploaded photograph (creating a product picture from text alone).
- Sending images directly to Mercado Livre or Shopee. They are saved to the product, and the existing
  listing flows pick them up from there.
- Choosing or reordering the product's main photograph in the storefront gallery; the existing reorder
  controls already do that.
- Video, animated or three-dimensional content.
- Generating for several products in one run.
- Changing the shape, field names or ordering of the five text results already agreed in
  `contracts/product-content.md`. This feature adds to that agreement; it does not rewrite it.
- Any spending cap, quota or budget alarm for image generation.
- Automatically verifying that a generated image faithfully reproduces the product.
