# Product content API contract

**Version**: 1.1 | **Date**: 2026-12-29 | **Features**: EDI-158 (1.0), EDI-160 (1.1)

This file is the agreement between the storefront (`voxelasduo-app`) and this AI service
(`voxelasduo-api`) for generating draft product content from photos and a seller's note. Both sides
build against this file. It describes the exchange, not an implementation: at the time of writing
the endpoint does not exist and the storefront talks to a local fake that follows this file exactly.

Every field name on the wire is `snake_case`.

---

## 1. Request

```http
POST /v1/product-content
Content-Type: multipart/form-data
```

| Part | Repeats | Required | Rules |
|---|---|---|---|
| `photos` | 1–5 times | yes | Media type `image/jpeg`, `image/png` or `image/webp`. At most 5 MB (5,242,880 bytes) each |
| `note` | once | no | Free text written by the seller. Absent and empty are equivalent |
| `generate_images` | once | no | **1.1** — `true` or `false`. Absent means `true` |
| `generate_text` | once | no | **1.1** — `true` or `false`. Absent means `true`. Covers the titles **and** the description together |
| `generate_objections` | once | no | **1.1** — `true` or `false`. Absent means `true` |
| `image_count` | once | no | **1.1** — integer 3–9. Absent means 3. Counts **scene** images; the measurement image is extra |

**Photo order is significant.** The seller's note may refer to "the second photo", so the order the
parts appear in is the order the service must reason about. Indexes on the wire are 0-based.

The storefront guarantees, before sending, that every photo is already in one of the three accepted
media types and within the size limit: HEIC/HEIF is converted to JPEG in the browser and every photo
is scaled to a longest side of at most 1568 px. The service still validates, because the contract —
not the caller — is what the service trusts.

A part that is switched off produces no result of its kind; `done` still arrives. **At least one
part must be switched on** — all three `false` is refused with `nothing_requested`. A request that
sends none of the four 1.1 parts behaves exactly as it did under version 1.0.

No authentication is defined by this version of the contract.

---

## 2. Response

On success the service answers `200 OK` with `Content-Type: text/event-stream` and streams the
result as Server-Sent Events.

### 2.1 Event order

The five event types always arrive in this order:

```text
titles  →  description (one or more)  →  dimensions  →  objections  →  image (zero or more)  →  image_summary  →  done
```

A receiver that sees one of the five **text** events out of this order MUST treat the run as failed
rather than reordering. Unknown events MUST be ignored rather than treated as failures.

The image events were added in 1.1 and sit between `objections` and `done`, so a receiver written
against 1.0 that ignores unknown events observes exactly the sequence 1.0 fixed. Events for parts
that were switched off are **absent** rather than empty: a run with `generate_text=false` sends no
`titles` and no `description`, and its first event is `dimensions` — or `image`, when the objections
were switched off too.

`dimensions` follows the facts behind the run rather than `generate_text`, which § 1 scopes to the
titles and the description together. It is therefore sent whenever either the text or the objections
were asked for, and omitted only by a run that asked for neither.

### 2.2 `titles`

Sent once. Both titles are always present and neither may be empty.

| Field | Type | Rule |
|---|---|---|
| `short` | string | 1–60 characters — the Mercado Livre limit |
| `long` | string | 1–120 characters — the Shopee limit |

Lengths are counted in Unicode characters, not bytes, so accented Portuguese counts as the seller
sees it.

### 2.3 `description`

Sent one or more times. Each event carries one piece of the description; the receiver concatenates
the pieces in arrival order, inserting nothing between them. At least one `description` event always
arrives before `dimensions`.

| Field | Type | Rule |
|---|---|---|
| `chunk` | string | A piece of the description. Empty only if it is not the only chunk |

### 2.4 `dimensions`

Sent once. **Dimensions are never invented.**

| Field | Type | Rule |
|---|---|---|
| `length_cm` | number \| null | Centimetres, greater than zero when present |
| `width_cm` | number \| null | Centimetres, greater than zero when present |
| `height_cm` | number \| null | Centimetres, greater than zero when present |
| `source` | `"prompt"` \| `"photo_estimate"` \| `"unknown"` | Where the measurements came from |

- `prompt` — the measurements were stated in the seller's note.
- `photo_estimate` — they were estimated from a photo (for example, a tape measure in shot).
- `unknown` — **no** measurement at all could be established. All three are then `null`.

When `source` is `prompt` or `photo_estimate`, **at least one** measurement is present and greater
than zero, and the others may be `null`. A note reading "20cm de altura" yields `height_cm: 20` with
`length_cm` and `width_cm` both `null`.

The service never fills a missing measurement with a guess to complete the shape — a `null` means
"not established" and must be shown as unknown rather than as zero.

> **Changed in 1.1.** Until 1.1, `prompt` and `photo_estimate` required all three measurements, and a
> partly known size was reported as `unknown` with three nulls. A receiver that assumed three-or-none
> must now handle a partial size. The change was made because the commonest note a seller writes
> states one dimension, and reporting it as no size at all discarded a measurement the seller had
> given — while the description generated in the same run quoted it back to them.

### 2.5 `objections`

Sent once. Between three and five items, inclusive.

| Field | Type | Rule |
|---|---|---|
| `items` | array | 3–5 entries |
| `items[].objection` | string | Non-empty — a concern a buyer is likely to raise |
| `items[].answer` | string | Non-empty — a short answer to that concern |

### 2.6 `image` *(1.1)*

Sent once per delivered image, **as each one completes**. Arrival order is therefore not request
order; `position` carries the intended order and the receiver sorts by it.

| Field | Type | Rule |
|---|---|---|
| `kind` | `"scene"` \| `"measurement"` | What the picture is |
| `position` | integer | 0-based place in the set |
| `media_type` | string | Always `image/jpeg` |
| `data_base64` | string | The image, base64-encoded. Decoded, it is square, about 1200×1200, and **at most 1 MB (1,048,576 bytes)** |

The product shown is the one in the uploaded photos, with its colour, shape, structure and
proportions **unchanged**. Only the surroundings differ between scene images.

At most one `measurement` image is sent in a run, and only when the product's size was established
— the same condition under which `dimensions.source` is not `unknown`. Its drawn figures agree with
the `dimensions` event of the same run. **Measurements are never invented**, in a picture any more
than in a field.

### 2.7 `image_summary` *(1.1)*

Sent once, after the last `image` and before `done`, whenever images were requested. It exists so
that a short set is always **stated** rather than silently returned.

| Field | Type | Rule |
|---|---|---|
| `requested` | integer | Scene images asked for |
| `delivered` | integer | Images actually delivered, the measurement image included |
| `measurement_included` | boolean | Whether a measurement image was delivered |

`delivered` may exceed `requested` by at most one, and only because of the measurement image. When
`delivered` is lower than `requested`, some images failed after their retry; the ones that arrived
are still valid and still usable.

### 2.8 `done`

Sent once, last, with an empty object as its data. **Its arrival is the only signal that the run
finished.** A stream that ends without `done` and without an `error` is an incomplete run and MUST be
treated as a failure.

---

## 3. Failures

Failures arrive on one of two paths, depending on whether the stream has opened.

### 3.1 Before the stream opens — HTTP status

Everything that can be judged from the request itself is answered as an ordinary HTTP response, with
`Content-Type: application/json`, before any event is sent.

| Status | `code` | When |
|---|---|---|
| 400 | `no_photo` | No `photos` part was sent |
| 400 | `too_many_photos` | More than five `photos` parts were sent |
| 400 | `unsupported_format` | A photo is not JPEG, PNG or WebP |
| 413 | `photo_too_large` | A photo exceeds 5 MB |
| 502 | `provider_failed` | The AI provider failed before producing anything |
| 400 | `invalid_image_count` | **1.1** — `image_count` is below 3 or above 9 |
| 400 | `nothing_requested` | **1.1** — `generate_images`, `generate_text` and `generate_objections` are all `false` |
| 502 | `image_provider_failed` | **1.1** — the image provider failed, or a time limit was passed, and no image could be delivered |

Body:

| Field | Type | Rule |
|---|---|---|
| `code` | string | One of the codes above |
| `message` | string | Readable, in Portuguese, safe to show the seller |
| `photo_index` | integer \| null | 0-based index of the offending photo, when one photo is at fault |

### 3.2 After the stream has opened — `error` event

Once the stream is open the status line is already sent, so any later failure arrives as an `error`
event. In practice this is `provider_failed`, which can happen after `titles` has already been
delivered.

| Field | Type | Rule |
|---|---|---|
| `code` | string | Same set as above |
| `status` | integer | The equivalent HTTP status, so one receiver path handles both |
| `message` | string | Readable, safe to show |
| `photo_index` | integer \| null | As above |

An `error` event **terminates the run**: no `done` follows it and no further results arrive.

`image_provider_failed` is deliberately distinct from `provider_failed`: it means the **images**
failed while the text results of the same run may be perfectly good. A receiver MUST keep, and MAY
apply, the text results it already received after an `image_provider_failed` error. Because the
image events come last, this almost always arrives as an `error` event rather than as an HTTP
status — the stream is open by then. The two request-level 1.1 codes always arrive as a status,
before any event.

### 3.3 Time limits *(1.1)*

Version 1.0's limits apply to the **text** and are unchanged: the titles within 30 seconds, the
text run within 120 seconds. They are independent of the images, so a slow image never delays the
titles.

The images have their own: each image within 60 seconds, and the image part of the run within
`45 + 40 × image_count` seconds — about 2 min 45 s for three images, 6 min 45 s for nine. Passing
either ends the image part with `image_provider_failed`; the text results already sent stand.

Each image that fails or times out is attempted **once** more. Whatever succeeded is then
delivered, and `image_summary` states how many of the requested number arrived.

---

## 4. Example — successful request

```http
POST /v1/product-content HTTP/1.1
Host: localhost:8000
Content-Type: multipart/form-data; boundary=----limite

------limite
Content-Disposition: form-data; name="photos"; filename="frente.jpg"
Content-Type: image/jpeg

<bytes>
------limite
Content-Disposition: form-data; name="photos"; filename="trena.jpg"
Content-Type: image/jpeg

<bytes>
------limite
Content-Disposition: form-data; name="note"

A segunda foto tem uma trena do lado. É um suporte de headset impresso em 3D, preto fosco.
------limite--
```

---

## 5. Example — successful event stream

```text
event: titles
data: {"short":"Suporte de Headset Preto Fosco Impresso em 3D","long":"Suporte de Headset em Impressão 3D Preto Fosco — Base Antiderrapante, Encaixe Universal para Fones Gamer e de Estúdio"}

event: description
data: {"chunk":"Suporte de headset impresso em 3D com acabamento preto fosco. "}

event: description
data: {"chunk":"A base larga mantém o fone estável na mesa e o encaixe aberto serve para modelos gamer e de estúdio."}

event: dimensions
data: {"length_cm":20,"width_cm":15,"height_cm":10,"source":"photo_estimate"}

event: objections
data: {"items":[{"objection":"Será que aguenta o peso de um headset pesado?","answer":"A base larga e o preenchimento interno sustentam fones de até 500 g sem tombar."},{"objection":"O plástico impresso não risca o fone?","answer":"A área de apoio é lisa e arredondada, sem cantos vivos em contato com o arco."},{"objection":"Serve no meu modelo de fone?","answer":"O encaixe é aberto e universal, pensado para arcos de até 4 cm de largura."}]}

event: done
data: {}
```

---

## 6. Example — failure before the stream opens

Six photos were sent:

```http
HTTP/1.1 400 Bad Request
Content-Type: application/json

{"code":"too_many_photos","message":"Envie no máximo 5 fotos.","photo_index":null}
```

A photo over the size limit:

```http
HTTP/1.1 413 Payload Too Large
Content-Type: application/json

{"code":"photo_too_large","message":"A foto 3 passa de 5 MB.","photo_index":2}
```

---

## 7. Example — failure after partial output

The provider failed after the titles had already been delivered:

```text
event: titles
data: {"short":"Suporte de Headset Preto Fosco Impresso em 3D","long":"Suporte de Headset em Impressão 3D Preto Fosco — Base Antiderrapante, Encaixe Universal para Fones Gamer e de Estúdio"}

event: description
data: {"chunk":"Suporte de headset impresso em 3D com acabamento "}

event: error
data: {"code":"provider_failed","status":502,"message":"A geração falhou. Tente de novo em alguns instantes.","photo_index":null}
```

No `done` follows. The receiver discards the partial result and shows the failure.

---

## 8. Example — dimensions that could not be established

```text
event: dimensions
data: {"length_cm":null,"width_cm":null,"height_cm":null,"source":"unknown"}
```

The storefront shows that the size is unknown and leaves the seller's own measurement fields
untouched.

---

## 9. Example — images only *(1.1)*

```http
POST /v1/product-content HTTP/1.1
Host: localhost:8000
Content-Type: multipart/form-data; boundary=----limite

------limite
Content-Disposition: form-data; name="photos"; filename="frente.jpg"
Content-Type: image/jpeg

<bytes>
------limite
Content-Disposition: form-data; name="note"

Suporte de headset preto fosco. Coloque numa mesa de madeira clara, com um monitor desfocado ao fundo.
------limite
Content-Disposition: form-data; name="generate_text"

false
------limite
Content-Disposition: form-data; name="generate_objections"

false
------limite
Content-Disposition: form-data; name="image_count"

4
------limite--
```

```text
event: image
data: {"kind":"scene","position":0,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image
data: {"kind":"scene","position":2,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image
data: {"kind":"scene","position":1,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image
data: {"kind":"scene","position":3,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image_summary
data: {"requested":4,"delivered":4,"measurement_included":false}

event: done
data: {}
```

`position` 2 arrived before `position` 1: images are sent as they complete, and the receiver orders
them by `position`.

---

## 10. Example — a measurement image, and one scene lost *(1.1)*

```text
event: image
data: {"kind":"scene","position":0,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image
data: {"kind":"scene","position":1,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image
data: {"kind":"measurement","position":3,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQEA"}

event: image_summary
data: {"requested":3,"delivered":3,"measurement_included":true}

event: done
data: {}
```

Three scene images were asked for, one failed after its retry, two arrived, and the measurement
image was produced because the size was established. `delivered` is 3: two scenes plus the
measurement image. The seller is told two of three scenes arrived; what arrived is theirs to use.

---

## 11. Changing this contract

This file and `src/catalog_ai/domain/product_content.py` are kept in step by
`tests/unit/test_contract_examples.py`, which parses the example streams above and validates them
against those models. A change to either side that the other does not follow fails the test, so the
examples here are executable, not decorative.

Changing a field name, a limit or the event order is a breaking change for the storefront: bump the
version at the top of this file and say so in the pull request.
