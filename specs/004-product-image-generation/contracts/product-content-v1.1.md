# Product content API contract — version 1.1 addition

**Status**: draft addition, to be merged into `contracts/product-content.md` at the repository root
during Phase B. **Feature**: EDI-160 | **Date**: 2026-12-29

This file is the *diff* against version 1.0, kept here so the plan can be reviewed without editing the
live agreement. When it is merged, the root contract's header becomes `**Version**: 1.1` and this file
remains as the record of what changed.

**Nothing in version 1.0 changes.** The five text results keep their names, their shapes, their value
rules and their relative order. A receiver written against 1.0 that ignores unknown events keeps
working against a 1.1 service without modification.

---

## 1. Request — added parts

Added to the `multipart/form-data` body of `POST /v1/product-content`. Every one is optional, and a
request that sends none of them behaves exactly as it did in version 1.0.

| Part | Repeats | Required | Rules |
|---|---|---|---|
| `generate_images` | once | no | `true` or `false`. Absent means `true` |
| `generate_text` | once | no | `true` or `false`. Absent means `true`. Covers the titles **and** the description together |
| `generate_objections` | once | no | `true` or `false`. Absent means `true` |
| `image_count` | once | no | Integer 3–9. Absent means 3. The number of **scene** images; the measurement image is not counted |

A part that is switched off produces no result of its kind. The `done` event still arrives.

**At least one part must be switched on.** All three `false` is refused with `nothing_requested`.

---

## 2. Response — added events

### 2.1 Event order, extended

```text
titles → description (1+) → dimensions → objections → image (0+) → image_summary → done
```

The five text results keep the order version 1.0 fixed. The image events sit between `objections` and
`done`, so a receiver that ignores them observes exactly the 1.0 sequence.

Events for parts that were switched off are simply absent — a run with `generate_text=false` sends no
`titles` and no `description`, and its first event is `dimensions` or `objections` or `image`.

A receiver that sees one of the five text events out of order MUST still treat the run as failed, as
in 1.0. Unknown events MUST be ignored rather than treated as failures.

### 2.2 `image`

Sent once per delivered image, **as each one completes**. Arrival order is therefore not request
order; `position` carries the intended order.

| Field | Type | Rule |
|---|---|---|
| `kind` | `"scene"` \| `"measurement"` | What the picture is |
| `position` | integer | 0-based place in the set |
| `media_type` | string | Always `image/jpeg` |
| `data_base64` | string | The image, base64-encoded. The decoded image is square, about 1200×1200, and **at most 1 MB (1,048,576 bytes)** |

The product shown is the one in the uploaded photographs, with its colour, shape, structure and
proportions unchanged. Only the surroundings differ between scene images.

At most one `measurement` image is sent in a run, and only when the product's size was established —
the same condition under which `dimensions.source` is not `unknown`. Its drawn figures agree with the
`dimensions` event of the same run.

### 2.3 `image_summary`

Sent once, after the last `image` and before `done`, whenever images were requested. Its purpose is
that a short set is always **stated** rather than silently returned.

| Field | Type | Rule |
|---|---|---|
| `requested` | integer | Scene images asked for |
| `delivered` | integer | Images actually delivered, including the measurement image |
| `measurement_included` | boolean | Whether a measurement image was delivered |

`delivered` may exceed `requested` by at most one, and only because of the measurement image. When
`delivered` is lower than `requested`, some images failed after their retry; the ones that arrived are
still valid and still usable.

---

## 3. Failures — added codes

Added to the table in §3.1. The existing five codes and their statuses are unchanged.

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_image_count` | `image_count` is below 3 or above 9 |
| 400 | `nothing_requested` | `generate_images`, `generate_text` and `generate_objections` are all `false` |
| 502 | `image_provider_failed` | The image provider failed, or a time limit was passed, and no image could be delivered |

`image_provider_failed` is deliberately distinct from `provider_failed`: it means the **images** failed
while the text results of the same run may be perfectly good. A receiver must keep and may apply the
text results it already received after an `image_provider_failed` error.

Because the image events come last, `image_provider_failed` almost always arrives as an `error` event
rather than as an HTTP status — the stream is open by then. The two request-level codes above always
arrive as an HTTP status, before any event.

---

## 4. Time limits

Version 1.0's limits apply to the text and are unchanged: the titles within 30 seconds, the text run
within 120 seconds. They are independent of the images, so a slow image never delays the titles.

The images get their own: each image within 60 seconds, and the image part of the run within
`45 + 40 × image_count` seconds — about 2 min 45 s for three images, 6 min 45 s for nine. Passing
either ends the image part with `image_provider_failed`; the text results already sent stand.

---

## 5. Example — a request asking for images only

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

## 6. Example — the event stream for that request

```text
event: image
data: {"kind":"scene","position":0,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image
data: {"kind":"scene","position":2,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image
data: {"kind":"scene","position":1,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image
data: {"kind":"scene","position":3,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image_summary
data: {"requested":4,"delivered":4,"measurement_included":false}

event: done
data: {}
```

Note that `position` 2 arrived before `position` 1: images are sent as they complete, and the receiver
orders them by `position`.

## 7. Example — a run with a measurement image and one image lost

```text
event: titles
data: {"short":"Suporte de Headset Preto Fosco Impresso em 3D","long":"Suporte de Headset em Impressão 3D Preto Fosco — Base Antiderrapante, Encaixe Universal"}

event: description
data: {"chunk":"Suporte de headset impresso em 3D com acabamento preto fosco. "}

event: dimensions
data: {"length_cm":20,"width_cm":15,"height_cm":10,"source":"prompt"}

event: objections
data: {"items":[{"objection":"Aguenta um headset pesado?","answer":"A base larga sustenta fones de até 500 g sem tombar."},{"objection":"O plástico risca o fone?","answer":"A área de apoio é lisa e arredondada."},{"objection":"Serve no meu modelo?","answer":"O encaixe é aberto, para arcos de até 4 cm."}]}

event: image
data: {"kind":"scene","position":0,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image
data: {"kind":"scene","position":1,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image
data: {"kind":"measurement","position":3,"media_type":"image/jpeg","data_base64":"/9j/4AAQSkZJRgABAQ..."}

event: image_summary
data: {"requested":3,"delivered":3,"measurement_included":true}

event: done
data: {}
```

Three scene images were asked for, one failed after its retry, two arrived, and the measurement image
was produced because the note stated the size. `delivered` is 3: two scene images plus the measurement
image. The seller is told two of three scenes arrived; what arrived is theirs to use.
