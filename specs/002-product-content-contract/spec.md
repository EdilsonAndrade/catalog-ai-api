# Feature Specification: Product Content Contract and Seller AI Content Panel

**Feature Branch**: `feat/EDI-158-product-content-contract-and-panel`
**Spec Directory**: `specs/002-product-content-contract`
**Linear Issue**: EDI-158
**Created**: 2026-12-28
**Status**: Draft
**Input**: Linear issue EDI-158 — "Define the product content API contract and build the AI content panel against a mock"

## Overview

A seller creating or editing a product in the admin panel writes the title, the description and the
dimensions by hand, once per marketplace. It is the slowest part of listing a product and the result
is uneven. The product record today has a single title, sized for the shorter of the two
marketplaces, so a title written for the longer one has nowhere to be kept at all.

The seller should instead be able to add a few product photos plus a short note in their own words
("the second photo has a tape measure", "this product is 20 x 15 x 10 cm") and get draft content
back: two titles sized for the two marketplaces, a description, the product dimensions, and the
objections a buyer is likely to raise with a short answer for each. The seller reviews and edits
everything before saving. Nothing is saved for them.

This feature delivers the two halves that can be built before the generation service itself exists:

1. **The agreement** — a written contract, kept in this repository, stating exactly what the store
   sends, what comes back, the order the results arrive in, and what happens on each failure. It is
   the single reference both sides build against.
2. **The panel** — the seller-facing panel in the product screen, built against a local fake that
   follows that agreement exactly, streaming and failures included. When the real service exists it
   is plugged in by pointing the panel at a different address, with no change to the panel.

The seller is on a phone most of the time, so the panel is designed for a narrow screen first and the
desktop layout follows.

## Clarifications

### Session 2026-12-28

- Q: Where should the local fake live, given the contract is in this repo and the panel is in the frontend? → A: In the frontend only — a request interceptor inside `../voxelasduo-app` replays the contract's result stream and its failures. Nothing needs to run in this repo for the panel to work end to end.
- Q: Which field naming convention should the contract fix for the result payloads? → A: `snake_case` everywhere, matching `photo_estimate` as the issue already writes it. The frontend maps to its own types at the client boundary.
- Q: How are the three failures delivered, given a provider failure can happen after results have already arrived? → A: Request-level failures (no photo, more than five, unaccepted format, photo over the size limit) are returned before the result stream opens. Once the stream is open, any failure arrives as an `error` result carrying the same code, so a failure after partial output is expressible.
- Q: What shape do the dimensions carry, and how is "unknown" expressed? → A: Always the same three measurements in centimetres plus an origin; when nothing could be established the measurements are empty and the origin is `unknown`. One shape to parse, and the panel's unknown state keys off the origin.
- Q: How does the plan satisfy Principle II when this repo's only deliverable is a markdown file? → A: Tests follow the code — the panel's unit and end-to-end tests live in the frontend repo, and this repo adds a test that parses the contract's own example stream against shared models, so the contract stays executable and this repo's test gate stays meaningful. The split is recorded in the plan's Complexity Tracking.

**Follow-up decision, same day** (raised as an open decision in the first plan and answered by the
product owner):

- Q: The long (Shopee, 120-character) title had no field in the product form. Should it get one, or stay panel-only with a copy control? → A: It gets a real field. An **optional** long-title field is added to the product form and to the product record, and "Apply to product" fills it. Products saved before this feature have no such field and MUST keep working untouched, with **no migration**. This moves a narrow persistence change into scope — see the Out of Scope section, which still excludes everything else about persistence.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The written agreement both sides build against (Priority: P1)

A developer about to build either half of this feature opens one file in this repository and finds
the whole agreement: what the store sends, the five results and the order they arrive in, and what
each failure looks like, with one worked example of a request and one worked example of a full
result stream. Nothing about the exchange has to be guessed or discovered by reading code.

**Why this priority**: Both the panel and the future generation service are built against this
agreement. Without it, the two halves drift apart and the panel has to be reworked when the real
service arrives. It is also the only part of this feature that has no dependency on anything else.

**Independent Test**: A developer who has never seen this feature reads the contract file alone and
can describe the request, name the five results in order with their fields, and state what the store
shows for each of the three failures — without opening any other file.

**Acceptance Scenarios**:

1. **Given** this repository, **When** a developer opens the contract file, **Then** it describes the
   request (how many photos, which photo formats, the per-photo size limit, and the optional note),
   the five results in their fixed order, and the three failures, with one example request and one
   example result stream.
2. **Given** the contract file, **When** a developer reads the result section, **Then** every result
   carries a named shape with its fields and limits, including which of the three origins a
   dimension set may carry and that the panel must be told when no size could be established.
3. **Given** the contract file and the local fake, **When** a developer compares them, **Then** the
   fake's requests, results and failures match the contract exactly, including the order of results
   and the three failures.

---

### User Story 2 - The seller gets draft content from photos and a note (Priority: P1)

A seller on the product create or edit screen presses "Generate with AI", adds between one and five
product photos and optionally types a short note, and sends. The panel shows a clear loading state,
then fills in as the results arrive: both titles with a live count against their own limit, the
description appearing progressively as it is produced, the dimensions with where they came from, and
three to five likely buyer objections each with a short answer.

**Why this priority**: This is the value the seller came for. With this story alone, and mock mode
on, the whole seller experience can be demonstrated and judged before any generation service exists.

**Independent Test**: With mock mode on and no service running, open the panel on the product
screen, add photos and a note, send, and watch the full result arrive and render — titles, streaming
description, dimensions with origin, and objections with answers.

**Acceptance Scenarios**:

1. **Given** the product create/edit screen on a 375 px wide viewport, **When** the seller presses
   "Generate with AI", **Then** a bottom sheet opens; on a desktop viewport the same panel opens at
   the side of the screen.
2. **Given** the open panel on a phone, **When** the seller adds photos from the camera, from the
   gallery or from the file picker, **Then** each added photo appears as a thumbnail the seller can
   remove.
3. **Given** the open panel on a desktop, **When** the seller drags photos onto the panel, **Then**
   they are added the same way as from the file picker.
4. **Given** five photos already added, **When** the seller tries to add a sixth, **Then** it is
   refused with a readable message and the five already added are untouched.
5. **Given** the open panel on a phone, **When** the seller taps the note field and the on-screen
   keyboard opens, **Then** the note field takes more than one line of text and the send control
   stays visible and reachable.
6. **Given** at least one photo added, **When** the seller sends, **Then** the panel shows a clear
   loading state until the first result arrives.
7. **Given** a run in progress, **When** the results arrive, **Then** the panel shows the short title
   with a live count against its 60-character limit and the long title against its 120-character
   limit, neither ever displayed over its limit; the description grows as it is produced; the
   dimensions are shown together with which of the three origins they carry; and three to five
   objections appear, each with its answer.
8. **Given** a run where no size could be established, **When** the dimensions arrive, **Then** the
   panel shows that the size is unknown rather than showing an invented measurement.

---

### User Story 3 - Only safe, right-sized photos leave the browser (Priority: P2)

A seller picks photos straight from their phone, where photos are often in the phone's own format
and far larger than the request allows. Before anything is sent, the browser converts and shrinks
each photo so that every photo that leaves is in one of the three accepted formats and within the
size limit. A photo that cannot be converted is reported, and the rest still go.

**Why this priority**: Without this, a large share of real phone photos would be refused by the
request rules and the seller would see failures they cannot act on. It is not P1 only because the
panel can be demonstrated first with already-acceptable photos.

**Independent Test**: Feed the preparation step a phone-format photo, an oversized photo and an
unconvertible photo, and confirm what comes out: converted, shrunk, and reported, respectively.

**Acceptance Scenarios**:

1. **Given** a photo in the phone's own format (HEIC/HEIF), **When** the seller sends, **Then** it is
   converted to one of the accepted formats before anything is sent.
2. **Given** a photo over the per-photo size limit or whose longest side is over the long-edge
   limit, **When** the seller sends, **Then** it is shrunk to within both limits before being sent.
3. **Given** any set of added photos, **When** the seller sends, **Then** every photo that leaves the
   browser is in one of the three accepted formats and within the per-photo size limit.
4. **Given** a phone-format photo that cannot be converted, **When** the seller sends, **Then** a
   readable message says which photo could not be prepared and the remaining photos are still sent.

---

### User Story 4 - The seller applies the draft to the product form (Priority: P2)

Having read and edited the draft, the seller presses "Apply to product". The product form's short
title, long title, description and dimension fields are filled with the draft so the seller can keep
reviewing and editing them in the form itself. Nothing is written to storage; saving stays an
explicit, separate act by the seller.

The long title needs a field of its own: the form has only a short title today, capped at the
shorter marketplace's limit. This story adds an optional long-title field to the form and to the
product record so the draft has somewhere to land and survives a save.

**Why this priority**: It is what turns a draft into the seller's actual listing, but it depends on a
finished result from Story 2.

**Independent Test**: With a finished mock result on screen, press "Apply to product" and confirm the
form fields — including the new long-title field — now hold the draft values and that no save has
happened.

**Acceptance Scenarios**:

1. **Given** a finished result in the panel, **When** the seller presses "Apply to product", **Then**
   the product form's short title, long title, description and dimension fields hold the values from
   the result.
2. **Given** the seller has pressed "Apply to product", **When** they look at the product, **Then**
   nothing has been saved and the fields are still editable.
3. **Given** the seller has edited a value in the panel before applying, **When** they press "Apply to
   product", **Then** the edited value is the one that lands in the form.
4. **Given** the long title is filled in the form, **When** the seller saves the product, **Then** the
   long title is kept with the product and is still there when the product is opened again.
5. **Given** the seller leaves the long title empty, **When** they save, **Then** the product saves
   normally and carries no long title at all.
6. **Given** a product saved before this feature existed, **When** the seller opens it for editing,
   **Then** it opens without error, its long-title field is empty, and saving it does not require
   filling the field.
7. **Given** the long-title field, **When** the seller types into it, **Then** a live count shows
   against the 120-character limit and the form refuses to save a longer value.

---

### User Story 5 - Every failure reads clearly to the seller (Priority: P2)

When a run fails, the seller sees a message that tells them what went wrong in terms they can act
on — a problem with the photos they chose, a photo that is too large, or a problem on the service's
side — rather than a code or a blank panel. Each of the three failures has its own message.

**Why this priority**: Failures are common with phone photos and flaky connections, and a panel that
fails silently is worse than no panel. It depends on Story 2 being on screen first.

**Independent Test**: With mock mode on, trigger each of the three failures in turn and confirm each
shows its own readable message and that the panel recovers enough for the seller to try again.

**Acceptance Scenarios**:

1. **Given** mock mode on, **When** a run fails because of the photos sent (none, too many, or an
   unaccepted format), **Then** the panel shows a readable message naming that cause.
2. **Given** mock mode on, **When** a run fails because a photo exceeds the per-photo size limit,
   **Then** the panel shows a readable message naming that cause, distinct from the previous one.
3. **Given** mock mode on, **When** a run fails because the generation service failed, **Then** the
   panel shows a readable message naming that cause, distinct from the other two.
4. **Given** a run where the titles have already arrived, **When** the generation service then
   fails, **Then** the panel reports the failure rather than presenting the partial result as
   finished, and "Apply to product" stays unavailable.
5. **Given** any of the three failures on screen, **When** the seller changes their photos or note,
   **Then** they can send again without reopening the panel.

---

### Edge Cases

- **Zero photos**: the seller presses send with only a note and no photo — the panel does not send and
  says at least one photo is needed.
- **A result arrives out of order, or the stream ends early without an error result**: the panel does
  not present a partial result as finished; it treats an incomplete run as a failure the seller can
  retry, distinct from the three named failures.
- **A description that arrives in pieces**: the panel must show the pieces joined as one growing
  description, never as separate fragments.
- **Fewer than three or more than five objections arrive**: the contract fixes the range; the panel
  shows what arrives without breaking, and the fake always stays inside the range.
- **The seller closes the panel mid-run**: the run is abandoned and no result is applied to the form.
- **The seller presses "Apply to product" over fields they already filled by hand**: the applied
  values replace what is there, so the panel states which fields applying overwrites.
- **A product saved before this feature is opened for editing**: it has no long title; the field
  shows empty, the product saves without it, and nothing is written back to products the seller does
  not edit.
- **The seller fills the long title by hand and never uses the panel**: the field works on its own;
  it is a product field, not a panel output.
- **A title arrives longer than its marketplace limit**: the panel never displays a title over its
  limit, and the count makes the overflow visible rather than silently truncating without a signal.
- **Duplicate photo added twice**: counted as two photos against the limit of five.

## Requirements *(mandatory)*

### Functional Requirements

#### The agreement

- **FR-001**: The repository MUST contain a written contract for the product content exchange at
  `contracts/product-content.md`.
- **FR-002**: The contract MUST describe the request: between one and five photos, the three
  accepted photo formats, the per-photo size limit of 5 MB, and the optional free-text note.
- **FR-003**: The contract MUST describe the five results and fix their order: titles, description
  (which may arrive in pieces), dimensions, objections, done.
- **FR-004**: The contract MUST state, for each result, its named shape and the limits on its
  fields, including the 60-character short title limit, the 120-character long title limit, the
  three origins a dimension set may carry (stated in the note, estimated from a photo, or unknown),
  and the three-to-five range for objections.
- **FR-005**: The contract MUST describe the three failures and when each applies: a bad set of
  photos (none, more than five, or an unaccepted format), a photo over the per-photo size limit, and
  a failure of the generation service.
- **FR-005a**: The contract MUST state that request-level failures are returned *before* the result
  stream opens, and that once the stream is open any failure arrives as an `error` result carrying
  the same code, so a failure after partial output is expressible. Both paths MUST carry the same
  named error code and a readable message.
- **FR-005b**: The contract MUST fix `snake_case` as the field naming convention for every result
  and error payload, so both halves build against one spelling.
- **FR-006**: The contract MUST include one worked example request, one worked example of a
  complete result stream, one example of a request-level failure, and one example of a failure that
  arrives after partial output.
- **FR-007**: The contract MUST state that dimensions are never invented: dimensions always carry
  the same three measurements in centimetres plus their origin, and when no size can be established
  from the note or the photos the measurements are empty and the origin is `unknown`.

#### The local fake

- **FR-008**: A local fake MUST reproduce the contract exactly — the same request rules, the same
  five results in the same order, the description arriving in pieces, and all three failures on
  both delivery paths (before the stream opens and after partial output).
- **FR-009**: The panel MUST be able to run end to end against the local fake with no generation
  service running, including a successful run and each of the three failures. The fake lives with
  the panel, as a request interceptor in the frontend, so nothing in this repository needs to run.
- **FR-010**: Switching the panel between the fake and a real service MUST be a configuration
  change only — the address the panel calls and a flag that selects the fake — with no change to the
  panel itself.

#### The panel

- **FR-011**: The product create/edit screen MUST offer a "Generate with AI" control that opens the
  panel as a bottom sheet on a narrow viewport and as a side panel on a wide one.
- **FR-012**: The panel MUST accept photos from the phone camera, from the gallery or file picker,
  and by dragging them onto the panel on a wide viewport.
- **FR-013**: Each added photo MUST appear as a thumbnail the seller can remove individually.
- **FR-014**: The panel MUST refuse a sixth photo with a readable message and leave the five already
  added in place.
- **FR-015**: The panel MUST refuse to send with no photo and say that at least one photo is needed.
- **FR-016**: The panel MUST offer a multi-line note field that stays usable on a narrow viewport,
  with the send control reachable while the on-screen keyboard is open.
- **FR-017**: The panel MUST show a clear loading state from the moment the seller sends until the
  first result arrives.
- **FR-018**: The panel MUST show both titles, each with a live count against its own limit, and MUST
  never display a title longer than that limit.
- **FR-019**: The panel MUST show the description growing as its pieces arrive, joined as one text.
- **FR-020**: The panel MUST show the three measurements together with which of the three origins
  they carry, and when the origin is `unknown` MUST show that the size is unknown rather than any
  measurement.
- **FR-021**: The panel MUST show the objections that arrive, each with its answer.
- **FR-022**: The panel MUST show a distinct readable message for each of the three failures,
  whether the failure arrived before the stream opened or after partial output.
- **FR-023**: After a failure, the seller MUST be able to change their photos or note and send again
  without reopening the panel.
- **FR-024**: The panel MUST treat an incomplete or out-of-order result as a failure rather than
  presenting it as a finished result.

#### Photo preparation in the browser

- **FR-025**: Before sending, the browser MUST convert any photo in the phone's own format
  (HEIC/HEIF) to an accepted format.
- **FR-026**: Before sending, the browser MUST shrink any photo whose longest side exceeds 1568 px
  or whose size exceeds 5 MB so that it is within both limits.
- **FR-027**: Only photos in one of the three accepted formats and within the per-photo size limit
  MUST ever leave the browser.
- **FR-028**: When a photo cannot be prepared, the panel MUST say which photo failed and MUST still
  send the remaining prepared photos.

#### Applying the draft

- **FR-029**: The panel MUST offer "Apply to product" on a finished result, which fills the product
  form's short title, long title, description and dimension fields with the current values shown in
  the panel.
- **FR-030**: Applying a draft MUST NOT save anything; the filled fields stay editable and saving
  stays a separate act by the seller.

#### The long-title field

- **FR-031**: The product form MUST offer a long-title field, separate from the existing short
  title, with a live count against its 120-character limit.
- **FR-032**: The long title MUST be optional. A product with no long title MUST save, load and
  behave exactly as it does today.
- **FR-033**: The product record MUST keep the long title when it is filled, so it survives a save
  and is present when the product is opened again.
- **FR-034**: Products saved before this feature MUST keep working with no migration and no
  backfill: an absent long title MUST be read as "not filled", never as an error or an empty string
  that has to be written back.
- **FR-035**: Saving MUST be refused with a readable message when the long title exceeds 120
  characters, consistent with how the form already treats its other length-limited text fields.
- **FR-036**: No other part of the product record may change. This feature adds one optional field
  and nothing else.

### Key Entities

- **Photo set**: the one to five photos the seller added for this run, each with its own prepared
  form and a thumbnail; counted against the limit of five.
- **Note**: the seller's free-text remark about the product and its photos; optional.
- **Titles**: a short title for the 60-character marketplace and a long title for the 120-character
  one. Both have a field in the product form; the long title's field is optional and is added by
  this feature.
- **Description**: the product description, produced in pieces and joined into one text.
- **Dimensions**: the product's length, width and height in centimetres, always carrying one of
  three origins — stated in the note, estimated from a photo, or unknown. When the origin is
  unknown all three measurements are empty.
- **Objection**: a concern a buyer is likely to raise, paired with a short answer; three to five per
  result.
- **Run**: one send from the panel, from the moment the seller sends until the result is complete or
  the run fails.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A developer who has not seen this feature can read the contract file alone and
  correctly describe the request, the five results in order and the three failures, without opening
  any other file.
- **SC-002**: A seller on a 375 px wide screen can go from opening the panel to a finished draft in
  at most five actions: open, add photos, type the note, send, apply.
- **SC-003**: With mock mode on and no generation service running, the panel completes a successful
  run and each of the three failures end to end.
- **SC-004**: No photo leaves the browser outside the three accepted formats or over the per-photo
  size limit, across a photo set that includes a phone-format photo and an oversized photo.
- **SC-005**: No title is ever displayed over its marketplace limit, and no dimension is ever shown
  as a measurement when no size was established.
- **SC-006**: Pointing the panel at a real service instead of the fake requires only a configuration
  change, with no edit to the panel.
- **SC-007**: Every rule above that can fail silently — photo conversion, shrinking, the photo count
  limit, the title limits, and reading the result stream — is covered by an automated test, and all
  of them pass.
- **SC-008**: The contract's own example stream is parsed by an automated test against the shared
  result shapes, so a contract that drifts from those shapes fails the build rather than being
  discovered by a reader.
- **SC-009**: A product saved before this feature opens, edits and saves with no error and no
  long title, proven by an automated test over a product record that lacks the field entirely — no
  migration is run and no existing product is rewritten.
- **SC-010**: A long title applied from the panel is still present after saving and reopening the
  product.

## Assumptions

- The panel is added to the existing product create/edit screen in the storefront admin; this
  feature does not introduce a new screen.
- The product form already has short title, description and dimension fields for the panel to fill.
  It has no long-title field, so this feature adds one — optional, and the only persistence change
  in scope.
- The two marketplaces the titles are sized for are Mercado Livre (60 characters) and Shopee (120
  characters); the limits, not the marketplace names, are what the panel enforces.
- Dimensions are the product's physical measurements in centimetres, read as length, width and
  height; shipping weight is not part of this feature.
- One seller uses the panel at a time on their own product; no collaboration or concurrency
  behaviour is in scope.
- The note has no length limit worth enforcing in the panel beyond what a text field naturally
  allows.
- A run is not resumable: closing the panel mid-run abandons it.
- Mock mode is a development and testing facility, not something a seller turns on.

## Out of Scope

- The real generation endpoint and any call to an AI provider. This feature writes the contract, not
  the endpoint.
- Image generation.
- Saving generated results automatically. Nothing the panel produces is persisted on the seller's
  behalf; the seller saves the product themselves, as they do today.
- Any change to how products are persisted **beyond the one optional long-title field** described in
  FR-031 to FR-036. No migration, no backfill, no change to any existing field, no change to how
  products are read or written other than carrying one more optional value.
- Publishing the long title to Shopee, or any other use of it beyond keeping it with the product.
  This feature gives the title a home; whichever item wires Shopee up will use it.
- Authentication on the endpoint.
- Prompt engineering and the quality of the generated copy.

## Dependencies

- The existing product create/edit screen and its title, description and dimension fields, which
  live in the frontend repository (`../voxelasduo-app`).
- Configuration that supplies the address the panel calls and the flag that selects the fake.
- This repository holds the contract and the shared result shapes; the panel, the fake and the
  panel's tests live in the frontend repository. The spec, plan and tasks stay here.
