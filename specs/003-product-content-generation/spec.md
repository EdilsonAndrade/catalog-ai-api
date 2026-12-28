# Feature Specification: Real Product Content Generation

**Feature Branch**: `feat/EDI-159-real-product-content-endpoint`
**Spec Directory**: `specs/003-product-content-generation`
**Linear Issue**: EDI-159
**Created**: 2026-12-28
**Status**: Draft
**Input**: Linear issue EDI-159 — "Generate real product content from photos and seller note"

## Overview

The agreement between the storefront and this service already exists in writing:
`contracts/product-content.md` at the root of this repository states what the store sends, the five
results and the order they arrive in, every field name, and what each failure looks like. The
seller-facing panel in the storefront already speaks that agreement — but it speaks it to a local
stand-in that invents its answers. The panel can be demonstrated; it cannot be used.

This feature makes the service answer for real. A seller adds one to five photos of a product and,
if they want, a short note in their own words, and gets back draft content to review and edit:
two titles sized for the two marketplaces they sell on, a description that appears progressively
rather than all at once at the end, the product's measurements when those can be established
honestly, and three to five concerns a buyer is likely to raise, each with a short answer. All of it
in Brazilian Portuguese, and all of it written to be found in search.

Two rules shape the whole feature, and the seller's trust depends on both:

- **Nothing is invented.** Measurements come from what the seller wrote, or from a reference object
  visible in a photo, or they are reported as unknown — never a plausible-looking guess. Objection
  answers may only state what is visible in the photos or written in the note.
- **The agreement is the authority.** Where this specification and `contracts/product-content.md`
  disagree, the contract wins. It is already executable: the shapes it describes live in
  `src/catalog_ai/domain/product_content.py`, and a test parses the contract's own example streams
  against them.

When this feature is done, the panel is pointed at this service for local development with the
stand-in switched off, and a seller submitting real photos sees real generated content.

## Clarifications

### Session 2026-12-28 (from the issue, recorded as settled before planning)

- Q: Should the service also return separate search-engine meta fields (meta title, meta
  description) on top of the agreed results? → A: No. Being search-oriented is a requirement on the
  wording of the titles and the description that already exist. The agreement gains no new field, so
  the storefront needs no change to read the result.
- Q: The issue named the measurements `width_cm`, `height_cm` and `depth_cm`, while the contract
  defines `length_cm`, `width_cm` and `height_cm`. Which wins? → A: The contract. The service
  fulfils `contracts/product-content.md` exactly; this feature changes no field name.
- Q: Which language is the generated text in? → A: Brazilian Portuguese, all of it.
- Q: When the seller's note states sizes **and** a reference object is visible in a photo, which
  wins? → A: The note. A size the seller stated is a fact they gave us; a photo estimate is only
  consulted when the note is silent.

### Session 2026-12-28

- Q: What does the service do when the generated content carries fewer than three or more than five objections? → A: Ask the model once more; if the second answer is still outside three to five, end the run as a provider failure. One retry, then a clear error, as the constitution's third principle requires — the service never ships a count the agreement forbids, and never invents or discards an objection to make the count fit.
- Q: Is a photo's format decided by the media type the request declares, or by the bytes? → A: By the bytes. Each photo's actual content is inspected and only real JPEG, PNG or WebP is accepted, whatever the request claims. The service trusts the agreement, not the caller, so a mislabelled photo is refused with `unsupported_format` rather than reaching the provider and surfacing as a confusing provider failure.
- Q: How long may a run take before it is abandoned? → A: Two limits. If the titles have not arrived within 30 seconds the run is abandoned as a provider failure, before the stream opens. The whole run gets 120 seconds; a run that exceeds it after the stream has opened ends with a provider-failure result.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The seller gets real draft content from photos and a note (Priority: P1)

A seller sends one to five photos of the product, in the order they want them considered, and
optionally a short note ("the second photo has a tape measure next to it", "it is a matte black 3D
printed headset stand"). The results come back as they are produced rather than in one lump at the
end: the two titles first, then the description piece by piece so the panel fills visibly, then the
measurements, then the objections, then a signal that the run has finished.

**Why this priority**: This is the whole point of the feature and the only story that delivers the
value the seller came for. Everything else protects it.

**Independent Test**: Send a request with photos and a note and observe the result stream: the five
results arrive, in the agreed order, with the agreed field names, and the finish signal closes the
run.

**Acceptance Scenarios**:

1. **Given** one to five valid photos and a note, **When** the seller asks for content, **Then** the
   titles arrive first, then one or more description pieces, then the measurements, then the
   objections, then the finish signal — in exactly that order and with no result repeated except the
   description pieces.
2. **Given** a run in progress, **When** the description is being written, **Then** each piece is
   delivered as it is produced, so the seller sees the text grow rather than waiting for the whole
   description; joining the pieces in arrival order, inserting nothing between them, reconstructs the
   description exactly.
3. **Given** no note at all, or an empty note, **When** the seller asks for content, **Then** the run
   succeeds on the photos alone and all five results still arrive.
4. **Given** a note that refers to a photo by position ("the second photo"), **When** the content is
   produced, **Then** that reference is understood as the second photo in the order the seller sent
   them.
5. **Given** a completed run, **When** the seller reads the content, **Then** every piece of
   generated text — both titles, the description, and every objection and answer — is in Brazilian
   Portuguese.

---

### User Story 2 - Content the seller can trust and a buyer can find (Priority: P1)

The seller must be able to publish what comes back without fact-checking it against the photos. A
measurement that was never established is reported as unknown rather than guessed, and an answer to a
buyer's concern never claims something the photos and the note do not show. At the same time the
titles and description have to earn their place in a marketplace search, so they lead with the words
a buyer would actually type.

**Why this priority**: Invented content is worse than no content: the seller publishes it, a buyer
receives something that does not match, and the seller carries the return. This rule is what makes
the generated content publishable rather than a draft to be verified line by line.

**Independent Test**: Run three cases — a note that states the sizes, a note that is silent with a
tape measure visible in a photo, and a note that is silent with no reference object anywhere — and
check the measurements and their stated origin in each. Separately, check both titles against their
character limits and read them for search orientation.

**Acceptance Scenarios**:

1. **Given** a note that states the product's sizes, **When** the measurements arrive, **Then** they
   match the note and their origin is recorded as coming from the note.
2. **Given** a note that says nothing about size but a photo with a reference object such as a tape
   measure in shot, **When** the measurements arrive, **Then** they are an estimate from that photo
   and their origin says so.
3. **Given** neither a stated size nor any reference object, **When** the measurements arrive,
   **Then** the origin is unknown and all three measurements are absent.
4. **Given** that only part of the size could be established — say the height but not the width —
   **When** the measurements arrive, **Then** the origin is unknown and all three measurements are
   absent. The service never completes the shape with a guess.
5. **Given** a completed run, **When** the seller reads the objections, **Then** there are between
   three and five of them, each with a non-empty answer, and no answer states anything that is not
   visible in the photos or written in the note.
6. **Given** a completed run, **When** the seller reads the titles, **Then** the short title is at
   most 60 characters and the long title at most 120, both are non-empty, and a title that would
   have exceeded its limit ends at the last whole word that fits rather than mid-word.
7. **Given** a completed run, **When** the seller reads the titles and the description, **Then** each
   leads with the terms a buyer would type — what the product is, what it is made of, its
   distinguishing attributes — rather than opening with marketing filler.

---

### User Story 3 - A request that breaks the agreement is refused plainly (Priority: P2)

A request that can be judged wrong from the request itself is answered as an ordinary refusal, with
a code the panel already knows and a readable message, before any content is generated and before
any streaming begins. The seller sees "this photo is too large", not a stream that dies halfway.

**Why this priority**: The storefront already checks these rules before sending, so in normal use
this path is never reached. It exists because the service trusts the agreement, not the caller — and
because a refusal that arrives after a half-finished stream is far harder for the panel to present.

**Independent Test**: Send each bad request — none, six photos, a disallowed format, an oversized
photo — and confirm each is answered with the agreed status and code and that no stream opened.

**Acceptance Scenarios**:

1. **Given** a request with no photo at all, **When** it arrives, **Then** it is refused with the
   agreed status and the `no_photo` code, and no result is ever sent.
2. **Given** a request with more than five photos, **When** it arrives, **Then** it is refused with
   the agreed status and the `too_many_photos` code.
3. **Given** a photo that is not JPEG, PNG or WebP, **When** the request arrives, **Then** it is
   refused with the `unsupported_format` code and the refusal names which photo is at fault, counting
   from zero.
4. **Given** a photo larger than 5 MB, **When** the request arrives, **Then** it is refused with the
   `photo_too_large` code and names which photo is at fault.
5. **Given** any of these refusals, **When** the seller receives it, **Then** the message is readable
   Portuguese that can be shown to them as it is, and no stream was opened.
6. **Given** a request with exactly one photo, or exactly five, each exactly at the size limit,
   **When** it arrives, **Then** it is accepted — the limits are inclusive.
7. **Given** a photo whose declared media type is one of the three but whose actual content is not,
   **When** the request arrives, **Then** it is refused with the `unsupported_format` code naming that
   photo's position, because the format is judged from the content and not from the label.

---

### User Story 4 - A failure is reported, never hidden (Priority: P2)

Generation can fail because the model provider fails. Before anything has been sent that is an
ordinary refusal; once results have started arriving the status has already been sent, so the
failure arrives as a final result of its own that ends the run. Either way the panel can tell the
seller something went wrong, and a run that simply stops without either a failure or a finish signal
is treated as failed.

**Why this priority**: Without this the seller faces a panel that spins forever, or worse, a
half-filled panel they mistake for a finished result.

**Independent Test**: Force a provider failure before the first result and confirm an ordinary
refusal with the provider-failure code; force one after the titles have been delivered and confirm a
failure result arrives, carrying the same code and its equivalent status, with no finish signal
after it.

**Acceptance Scenarios**:

1. **Given** the model provider fails before any result has been produced, **When** the seller asks
   for content, **Then** they receive an ordinary refusal carrying the `provider_failed` code and
   status 502, and no stream is opened.
2. **Given** the titles have already been delivered, **When** the provider then fails, **Then** a
   failure result carrying the `provider_failed` code and status 502 is sent, the run ends there, and
   no finish signal and no further results follow.
3. **Given** a failure result has been sent, **When** the panel receives it, **Then** its message is
   readable and safe to show the seller, and it names no provider internals, no credential and no
   stack trace.
4. **Given** any failed run, **When** its record is inspected afterwards, **Then** the run's input
   summary, the calls it made, its output and its error are traceable in the service's logs, with no
   secret and no personal data written there.

---

### User Story 5 - The seller's panel runs on the real service (Priority: P3)

A developer running both projects locally switches the panel off the stand-in and onto this service,
and the panel — unchanged — fills with real content from real photos.

**Why this priority**: It is the proof that the agreement held: the panel was built blind against the
contract and needs no change to meet the real thing. It comes last because it depends on every other
story being done.

**Independent Test**: Start this service, run the storefront with the stand-in off and its address
pointed here, submit real photos in the product screen, and watch the panel fill.

**Acceptance Scenarios**:

1. **Given** both projects running locally with the stand-in switched off and the storefront pointed
   at this service, **When** a seller submits real photos in the product screen, **Then** the panel
   fills with real generated content — titles with their live character counts, the description
   growing as it arrives, the measurements with their origin, and the objections with their answers.
2. **Given** the same local setup, **When** the service is not running or fails, **Then** the panel
   shows its existing failure state rather than hanging.
3. **Given** this feature is complete, **When** the storefront panel's own code is examined, **Then**
   nothing in it changed but configuration.

---

### Edge Cases

- **A title the model writes too long.** The limits are the service's responsibility, not the
  model's: a title over its limit is cut at the last whole word inside the limit before it is sent.
  If even the first word does not fit, it is cut at the limit, because an empty title breaks the
  agreement.
- **Too few or too many objections.** The agreement allows three to five. Two or six triggers one
  retry; a second answer still outside the range ends the run as a provider failure (FR-016).
- **A run that stalls.** The provider can be slow rather than failing outright. The titles must
  arrive within 30 seconds or the run is abandoned before the stream opens; the whole run is capped
  at 120 seconds (FR-017). These are abandonment limits, not the targets in SC-001.
- **Output that cannot be read.** The model can answer in a shape that does not fit the agreement
  (a missing title, a measurement that is text rather than a number). This is handled as the
  constitution requires — one retry, then a clear failure — and never passed through half-validated.
- **A note that contradicts the photos.** The note is the seller's own statement and is trusted for
  sizes; the photos are the authority for what the product looks like. Nothing is reconciled
  silently in a way that invents a third version.
- **The seller closes the panel mid-run.** The run stops; no result and no failure needs to be
  delivered to a receiver that has gone.
- **A note of extreme length.** A note far longer than a few sentences is accepted — the agreement
  sets no limit on it — and does not break the run.
- **Photos that show no product.** The content produced must still be honest: no measurement, and
  objections that only state what can be seen.
- **A photo whose label lies.** A file sent as `image/jpeg` whose content is something else is
  refused as an unsupported format, naming that photo's position — it never reaches the provider.

## Requirements *(mandatory)*

### Functional Requirements

**The exchange**

- **FR-001**: The service MUST accept a request carrying one to five photos in a significant order
  plus an optional free-text note, exactly as `contracts/product-content.md` §1 describes.
- **FR-002**: The service MUST deliver its results as a stream of named results in the fixed order
  titles → description (one or more) → measurements → objections → finish, as §2.1 describes, and
  MUST NOT reorder them.
- **FR-003**: The service MUST use the field names and value rules of
  `contracts/product-content.md` exactly, including `length_cm`, `width_cm`, `height_cm` and the
  three origin values, and MUST NOT add, rename or omit a field.
- **FR-004**: The service MUST deliver the titles as soon as they are known, without waiting for the
  description, so the panel fills from the top.
- **FR-005**: The service MUST deliver the description in pieces as it is produced, such that joining
  the pieces in arrival order with nothing between them reproduces the description, and at least one
  piece MUST arrive before the measurements.
- **FR-006**: The service MUST send the finish signal exactly once, last, and only when the run
  genuinely completed.
- **FR-007**: The service MUST reason about the photos in the order they were received, so a note
  that refers to a photo by position is understood correctly.

**The content**

- **FR-008**: All generated text MUST be in Brazilian Portuguese.
- **FR-009**: Both titles MUST be search-oriented — leading with the product's searchable terms
  (what it is, what it is made of, its distinguishing attributes) — and so MUST the description.
- **FR-010**: The short title MUST be at most 60 characters and the long title at most 120, counted
  in characters as the seller sees them rather than in bytes, and both MUST be non-empty.
- **FR-011**: A title that would exceed its limit MUST be cut at the last whole word that fits inside
  the limit; where no whole word fits, it is cut at the limit rather than left empty.
- **FR-012**: Measurements MUST come from the note when the note states sizes, otherwise from an
  estimate against a reference object visible in a photo, otherwise MUST be reported as unknown; the
  origin MUST say which of the three it was.
- **FR-013**: When the origin is unknown all three measurements MUST be absent, and when any
  measurement is absent the origin MUST be unknown. A partially established size is unknown; the
  service MUST NOT complete the shape with a guess.
- **FR-014**: Objection answers MUST state only what is visible in the photos or written in the note.
- **FR-015**: Every run MUST produce between three and five objections, each with a non-empty concern
  and a non-empty answer.
- **FR-016**: When the generated content carries fewer than three or more than five objections, the
  service MUST ask the model once more; if the second answer is also outside three to five, the run
  MUST end as a provider failure. The service MUST NOT trim, pad or invent objections to fit the
  range.

**Failures**

- **FR-017**: A run MUST be bounded by two limits rather than left open indefinitely: if the titles
  have not been produced within 30 seconds the run MUST be abandoned as a provider failure, delivered
  as an ordinary refusal because no stream has opened yet; and the run as a whole MUST NOT exceed 120
  seconds, after which it ends with a provider-failure result on whichever path applies.
- **FR-018**: Everything that can be judged from the request itself — no photo, more than five
  photos, a format other than JPEG/PNG/WebP, a photo over 5 MB — MUST be answered as an ordinary
  refusal carrying the agreement's status and code, before any result is sent and before any stream
  is opened. A photo's format MUST be judged from its actual content, not from the media type the
  request declares, so a photo whose label and content disagree is refused as an unsupported format.
- **FR-019**: A refusal caused by one particular photo MUST name that photo by its zero-based
  position.
- **FR-020**: A provider failure before the stream opens MUST be answered as an ordinary refusal
  carrying the provider-failure code and status 502.
- **FR-021**: A failure after the stream has opened MUST be delivered as a failure result carrying
  the same code and its equivalent status, MUST end the run, and MUST NOT be followed by a finish
  signal or any further result.
- **FR-022**: Every message shown to the seller MUST be readable Portuguese that is safe to display,
  and MUST NOT expose provider internals, credentials or diagnostic traces.
- **FR-023**: Generated content that cannot be read into the agreement's shapes MUST be retried once
  and then reported as a clear failure, and MUST NOT be delivered half-validated.
- **FR-024**: Every run MUST be traceable in the service's logs — its input summary, the calls it
  made, its output and any error — with no secret and no personal data recorded.

**Delivery**

- **FR-025**: The instructions given to the model MUST live as versioned files in the repository, not
  as text embedded in the logic that uses them.
- **FR-026**: The storefront panel MUST work against this service in local development with the
  stand-in switched off and with no change to the panel's own code.
- **FR-027**: The existing test that validates the contract document's own example streams MUST keep
  passing unchanged.

### Key Entities

- **Photo set**: one to five images in a significant order, each genuinely JPEG, PNG or WebP by
  content and at most 5 MB. Position matters, because the note may refer to it.
- **Seller note**: optional free text in the seller's own words. Absent and empty mean the same
  thing. It is the authority for stated sizes.
- **Titles**: a short title for the shorter marketplace and a long one for the longer, both
  non-empty, both search-oriented, each within its own character limit.
- **Description**: one body of text delivered as an ordered series of pieces.
- **Measurements**: three lengths in centimetres plus an origin recording whether they came from the
  note, from a photo estimate, or could not be established at all.
- **Objection**: a concern a buyer is likely to raise, paired with a short answer grounded only in
  the photos and the note. A run carries three to five.
- **Failure**: a code, a readable message, optionally the position of the offending photo, and — once
  the stream is open — the equivalent status, so the panel handles both paths the same way.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For a request of one to five valid photos, the seller sees the first content appear
  within 10 seconds of sending and the run finishes within 60 seconds, in the typical case. These are
  targets; the hard limits at which a run is abandoned are 30 seconds to first content and 120 seconds
  overall (FR-017).
- **SC-002**: 100% of successful runs deliver the five results in the agreed order with the agreed
  field names — verified by the receiver rejecting nothing it is sent.
- **SC-003**: Across a set of at least 10 hand-checked real runs, no run reports a measurement that
  cannot be traced to either the note or a reference object in a photo, and no objection answer
  states anything absent from both.
- **SC-004**: 100% of runs produce a short title within 60 characters and a long title within 120,
  both non-empty, with no title cut mid-word.
- **SC-005**: 100% of runs end either with the finish signal or with a failure carrying a code — none
  simply stop.
- **SC-006**: Every refusal that can be judged from the request itself is answered before the stream
  opens, in 100% of cases.
- **SC-007**: A seller with photos in hand gets publishable draft content without editing any field
  by hand first, so listing a product no longer begins with a blank title, description and dimension
  form.
- **SC-008**: The storefront panel's own code changes by zero lines to move from the stand-in to the
  real service — configuration only.

## Assumptions

- `contracts/product-content.md` is authoritative and does not change in this feature. The shapes
  already in `src/catalog_ai/domain/product_content.py` are reused rather than restated.
- The storefront already validates format, count and size before sending, so the refusal paths exist
  for correctness rather than for everyday use.
- The storefront's local configuration already points at this service's local address with the
  stand-in off, so Story 5 is expected to be verification plus, at most, a configuration touch-up.
  No other storefront change is in scope.
- The limits are inclusive: exactly five photos is allowed, and a photo of exactly 5 MB is allowed.
- A note that states sizes outranks a photo estimate; a photo estimate is consulted only when the
  note is silent about size.
- Content that cannot be read into the agreement's shapes is retried once and then fails clearly,
  as the constitution's third principle requires.
- When the receiver disconnects mid-run, the run is simply abandoned; nothing needs to be delivered.
- No authentication is defined by this version of the agreement, so none is added here.
- Nothing is persisted: the results are handed to the seller's panel and the service keeps no copy.

## Out of Scope

- Generating or editing product images.
- Saving results to the database. The storefront owns the data and the seller saves what they
  approve.
- Publishing to any marketplace.
- Authentication or any form of caller identity.
- Product weight.
- Any change to `contracts/product-content.md`.
- Any storefront change beyond local configuration.
