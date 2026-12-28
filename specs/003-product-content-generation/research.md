# Phase 0 Research: Real Product Content Generation

**Feature**: `specs/003-product-content-generation` | **Date**: 2026-12-28

Every decision below was checked against the installed SDK version (`anthropic 2.25.0`), the
repository's own code, or the Anthropic API reference — not from memory. Where a decision was
already settled by the Linear issue or the clarify session, it is recorded here as *given* rather
than re-opened.

---

## 1. Where the two model calls hang off the port

**Decision**: Add a second Protocol, `ProductContentLlmPort`, to
`src/catalog_ai/application/ports.py`, alongside the existing `LlmPort`. It declares two async
operations, both shaped in domain terms:

```python
async def draft_product_facts(photos: Sequence[Photo], note: str) -> ProductFacts
def stream_description(photos: Sequence[Photo], note: str, titles: Titles) -> AsyncIterator[str]
```

`AnthropicLlm` satisfies both protocols — it stays the single adapter the constitution's Principle
III requires, and `get_llm` in `api/dependencies.py` keeps being the only place it is constructed.

**Rationale**: `LlmPort` today is `generate_text(prompt: str) -> str`, and its own docstring says
structured output, streaming and tool use "attach to the first feature that actually needs them".
This is that feature. But adding the two methods *to* `LlmPort` would break every existing stand-in:
`tests/fakes.py` defines `RaisingLlm` and `StubLlm` with `generate_text` alone, and the whole point
of a structural Protocol is that a stand-in implements what it is actually asked for. `GET /health`
must keep using a stand-in that implements one method, not three.

A second Protocol in the same module also keeps the two calls' signatures domain-shaped. Returning
`ProductFacts` rather than raw text is what lets the use case "depend only on the LLM port" (the
issue's architecture decision) while the Anthropic tool schema, the prompt files and the SDK stay
inside the adapter.

**Alternatives considered**:

- *Extend `LlmPort` with the two methods* — rejected: breaks the existing fakes and forces every
  future text-only stand-in to implement vision and streaming it never calls.
- *A generic `structured_call(schema, images, prompt) -> dict`* — rejected: pushes the Anthropic tool
  schema and the JSON shape into the application layer, so the use case would depend on the
  provider's idea of structured output rather than on the product's.

---

## 2. Sending the two calls, concretely

**Decision**:

| | Call 1 — facts | Call 2 — description |
|---|---|---|
| Client | `anthropic.AsyncAnthropic` | same client |
| Method | `await client.messages.create(...)` | `async with client.messages.stream(...) as s: async for text in s.text_stream` |
| Output | one strict tool call | streamed text |
| `max_tokens` | 16 000 | 64 000 |
| `tool_choice` | left at its default `auto` | — |

The facts tool is declared with `strict: True` and an `input_schema` carrying
`additionalProperties: false` plus a `required` list naming every property.

**Rationale**: Three facts from the API reference shape this and would each have caused a 400 or a
silent failure if guessed:

1. **Forcing a tool call is rejected on the current models.** `tool_choice={"type": "tool", ...}` and
   `{"type": "any"}` return a 400 on Claude Sonnet 5.6 and Claude Opus 5.6 — and
   `CATALOG_AI_MODEL` defaults to `claude-sonnet-5-6`. The tool call is therefore steered from the
   prompt file ("call the tool `registrar_conteudo_do_produto`…") with `strict: True` enforcing the
   schema, and the use case treats "no tool call came back" as an invalid answer, not as success.
2. **`stop_reason` must be checked before the tool input is read.** A strict-schema run can end with
   `stop_reason == "schema_enforcement_failed"` (HTTP 200) or `"refusal"` or `"max_tokens"`; in each
   of those the `tool_use` block must not be trusted. Only `stop_reason == "tool_use"` means the
   input validated.
3. **Sampling parameters are rejected.** `temperature`, `top_p` and `top_k` return a 400 on these
   models, so none is sent. Thinking is left unset (adaptive is the only mode these models accept)
   and effort is left at its default rather than tuned blind.

**Alternatives considered**:

- *Structured outputs (`output_config.format`) instead of a strict tool* — a reasonable fit and
  arguably simpler, but the issue settled on "tool use with a strict schema", and the two are
  equivalent for this shape. Recorded here so the choice is visible rather than silently swapped.
- *One call that both returns the facts and writes the description* — rejected: the contract requires
  `titles` to arrive before the description is written, which is exactly what two calls give.

---

## 3. Photos on the wire and in the request

**Decision**: Each photo becomes an `image` content block,
`{"type": "image", "source": {"type": "base64", "media_type": ..., "data": ...}}`, in the order
received, placed *before* the text block of the same user message. The same photo blocks go to both
calls. Base64 is produced in the adapter; the domain carries raw `bytes`.

**Rationale**: Order is significant per the contract (the note may say "the second photo"), and the
API preserves content-block order. The media type sent is the one the service *verified* from the
bytes (§4), never the one the request declared. The storefront already caps each photo at 1568 px on
its longest side and 5 MB, so no resizing happens here.

---

## 4. Judging a photo's format

**Decision**: Sniff the leading bytes in the domain layer — `\xff\xd8\xff` for JPEG,
`\x89PNG\r\n\x1a\n` for PNG, and `RIFF....WEBP` for WebP — and ignore the declared media type
entirely.

**Rationale**: The clarify session settled that the content decides. Implementing it needs no
library: `imghdr` was removed from the standard library in Python 3.13 and is deprecated in 3.12, and
pulling in Pillow to read four bytes would be a dependency the constitution asks us to justify and
we cannot. Byte inspection is pure, so it lives in `domain` and is unit-testable without fixtures
bigger than a few bytes.

---

## 5. Streaming SSE out of FastAPI

**Decision**: `fastapi.responses.StreamingResponse` with `media_type="text/event-stream"` and a
small hand-written encoder in the API layer:
`f"event: {name}\ndata: {json}\n\n"`. No SSE library.

**Rationale**: The contract's wire format is four lines per event; `sse-starlette` would add a
dependency to produce the same bytes, and Principle IV asks for every dependency to be justified. The
encoder is pure string work, so it gets its own unit test against the contract's example stream.

Headers set alongside: `Cache-Control: no-cache` and `X-Accel-Buffering: no`, so a proxy in front of
the service cannot buffer the stream into one lump and defeat the whole point of streaming.

---

## 6. Answering 400/413/502 *before* the stream opens

**Decision**: The endpoint does the work in three stages:

1. Validate the request (count, content-sniffed format, size). A failure returns a plain
   `JSONResponse` with the contract's status and body. Nothing else has run.
2. Start the use case's async generator and `await` its **first** event. If the provider fails here,
   `ProviderFailure` surfaces as an exception and the endpoint returns a 502 `JSONResponse` — still
   no stream.
3. Only once that first event is in hand, return a `StreamingResponse` whose generator yields the
   held first event and then drains the rest.

**Rationale**: `StreamingResponse` sends the status line as soon as it is returned, so any decision
about the status has to be made before that. Pulling one event first is what makes the contract's
two failure paths implementable at all: everything judged before the titles exist is an HTTP status,
everything after is an `error` event. This "pull one, then stream the rest" shape is the single most
important design point in the feature, and the integration tests assert both sides of it.

---

## 7. The two time limits

**Decision**: `asyncio.timeout(30)` around the facts call, and `asyncio.timeout(120)` around the
whole run, both as domain constants. The Anthropic client is additionally constructed with
`timeout=` and `max_retries=0`.

**Rationale**: `asyncio.timeout` is standard library from 3.11 and the project requires 3.12+, so no
dependency. `max_retries=0` is deliberate: the SDK retries twice by default, which would silently
triple the wall-clock time the 30-second limit is meant to bound, and FR-016/FR-023 already define
exactly one retry at the level where it is meaningful.

A timeout before any result is a provider failure on the HTTP path; one after the stream has opened
is a provider-failure `error` event. Both map through the same code as any other provider failure.

---

## 8. Where prompts live

**Decision**: Two files, loaded by a tiny loader in `infrastructure`:

```text
prompts/product_content_facts.pt-BR.v1.md
prompts/product_content_description.pt-BR.v1.md
```

The loader reads them with `importlib.resources`-free plain `pathlib` relative to the repository
root, caches them per process, and fails loudly if a file is missing.

**Rationale**: Principle III requires versioned prompt files, never strings in logic. The `v1` in the
name is the version, so a changed prompt is a new file and a diff reviewers can read. The loader must
live in `infrastructure` because `tests/unit/test_architecture.py` forbids `pathlib` and `os` in
`domain` and `application` — the guard would fail the build otherwise, which is the rule doing its
job.

---

## 9. The one new dependency

**Decision**: Add `python-multipart>=0.0.37` to `[project.dependencies]`.

**Rationale**: FastAPI cannot parse `multipart/form-data` without it — `File`/`Form` parameters raise
at import time. It was absent when this research was written (verified:
`importlib.util.find_spec("multipart")` returned `None`) and has since been added to `pyproject.toml`
and `uv.lock`, and the contract's request is multipart by definition,
so there is no way to deliver the feature without it. It is the only dependency this feature adds;
SSE, timeouts, format sniffing and base64 all use the standard library.

---

## 10. Testing the stream without a live model

**Decision**: Integration tests drive the app with `httpx.AsyncClient(transport=ASGITransport(...))`
and read the response with `client.stream(...)`, asserting the event sequence line by line. The
provider is substituted through `app.dependency_overrides[get_product_content_llm]` with a fake that
can be told to fail before the first event or part-way through the description.

A single live test lives in `tests/live/`, marked `@pytest.mark.skipif(os.getenv("RUN_LIVE_TESTS") != "1")`,
and is the only test permitted to reach the real API.

**Rationale**: Principle III forbids live model calls in unit and integration tests; Principle II
requires an end-to-end test per user story. `ASGITransport` gives a real HTTP round trip through the
real routing, middleware and streaming machinery without a socket, so the test exercises the
"pull one, then stream" sequencing rather than a mock of it.

---

## 11. Logging

**Decision**: One `logging.getLogger(__name__)` in the use case and one in the adapter. Per run:
photo count and total bytes, note length (never the note text), which calls were made, how long each
took, the objection count, the dimension source, and any failure with its code. Never the note, never
the photo bytes, never a credential.

**Rationale**: Principle III requires input, calls, output and errors to be traceable with no secrets
or personal data. The note is seller-written free text and may name a person or an address, so its
length is logged and its content is not.
