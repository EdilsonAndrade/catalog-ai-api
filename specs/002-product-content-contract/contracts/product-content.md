# Product content API contract

**Status**: Phase 1 draft — promoted to `contracts/product-content.md` at the repository root during
implementation (FR-001). This copy is the design artifact; that copy is the deliverable.

**Version**: 1.0 | **Date**: 2026-12-28 | **Feature**: EDI-158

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

**Photo order is significant.** The seller's note may refer to "the second photo", so the order the
parts appear in is the order the service must reason about. Indexes on the wire are 0-based.

The storefront guarantees, before sending, that every photo is already in one of the three accepted
media types and within the size limit: HEIC/HEIF is converted to JPEG in the browser and every photo
is scaled to a longest side of at most 1568 px. The service still validates, because the contract —
not the caller — is what the service trusts.

No authentication is defined by this version of the contract.

---

## 2. Response

On success the service answers `200 OK` with `Content-Type: text/event-stream` and streams the
result as Server-Sent Events.

### 2.1 Event order

The five event types always arrive in this order:

```text
titles  →  description (one or more)  →  dimensions  →  objections  →  done
```

A receiver that sees an event out of this order MUST treat the run as failed rather than reordering.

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
- `unknown` — no size could be established. **All three measurements are then `null`.**

When `source` is `prompt` or `photo_estimate`, all three measurements are present and greater than
zero. The service never fills a missing measurement with a guess to complete the shape: if only part
of the size is known, `source` is `unknown` and all three are `null`.

### 2.5 `objections`

Sent once. Between three and five items, inclusive.

| Field | Type | Rule |
|---|---|---|
| `items` | array | 3–5 entries |
| `items[].objection` | string | Non-empty — a concern a buyer is likely to raise |
| `items[].answer` | string | Non-empty — a short answer to that concern |

### 2.6 `done`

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

## 9. Changing this contract

This file and `src/catalog_ai/domain/product_content.py` are kept in step by
`tests/unit/test_contract_examples.py`, which parses the example streams above and validates them
against those models. A change to either side that the other does not follow fails the test, so the
examples here are executable, not decorative.

Changing a field name, a limit or the event order is a breaking change for the storefront: bump the
version at the top of this file and say so in the pull request.
