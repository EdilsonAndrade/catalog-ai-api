# Catalog AI API

AI service for the app.

This repository hosts the app's AI agents. It is a separate service from the Next.js app: the Next.js API keeps owning the database and all business logic, and
calls this service only for AI features.

## Why a separate service

- **Clear boundary.** AI work (prompting, model calls, vision, retries, cost control)
  evolves at a different pace than product CRUD. Keeping it apart avoids mixing the two.
- **One place for agents.** Every agent lives here, with shared plumbing: prompt
  templates, model selection, schema validation of outputs, observability, rate limits.
- **Independent scaling and deploys.** AI calls are long-running and expensive; they can
  be scaled, timed out, and rolled back without touching the app.
- **No duplicated data ownership.** This service is stateless with respect to product
  data. It never writes to the app database.

## Responsibilities

**This service does:**
- Expose HTTP endpoints for AI features.
- Call LLM / vision providers, handle retries, timeouts and fallbacks.
- Validate and normalize model output into a stable response schema.
- Support streaming where the UX benefits from it.

**This service does not:**
- Own or migrate the database.
- Handle user accounts, sessions, billing, or authorization policy.
- Store product records. Anything it returns is persisted by the Next.js API.

## Architecture

```
app (Next.js)
  ├── owns: Postgres / schema / migrations
  ├── owns: auth, sessions, permissions, billing
  └── calls ──► Catalog AI API (this service)
                  ├── AI agents
                  └── calls ──► model providers
```

Request flow for an AI feature:

1. The client calls the Next.js API.
2. Next.js authorizes the user and gathers whatever context the agent needs.
3. Next.js calls this service with that context (service-to-service, shared secret).
4. This service runs the agent and returns structured output.
5. Next.js persists the result and returns it to the client.

The client never talks to this service directly.

## Agents

### 1. Product content from photos — `POST /v1/product-content`

Given one to five photographs of a product and an optional note from the seller, stream back
the draft of a marketplace listing: two titles, a description, the dimensions and the buyer
objections worth answering.

The written agreement is [`contracts/product-content.md`](contracts/product-content.md). It is
the contract the storefront parses against, and the examples in it are re-validated against the
models in `src/catalog_ai/domain/product_content.py` on every test run, so the prose and the
code cannot drift apart silently.

#### The request

`multipart/form-data`, with:

| Part | Required | What it is |
|------|----------|------------|
| `photos` | yes | One to five image parts, each at most 5 MB. JPEG, PNG or WebP — decided by the bytes, never by the declared type. Order is significant: a note may say *"a segunda foto"*. |
| `note` | no | A short line from the seller. Absent, empty and blank are the same thing. |

```bash
curl -N http://localhost:8000/v1/product-content \
  -F photos=@frente.jpg \
  -F photos=@trena.jpg \
  --form-string 'note=A segunda foto tem uma trena do lado.'
```

#### The response

`200 text/event-stream`, with the events always in this order:

```text
titles → description (repeats) → dimensions → objections → done
```

`titles` arrives before the description is finished, which is the whole reason the run is two
model calls rather than one: the panel can show the titles while the prose is still being
written. `done` carries nothing, and its arrival is the **only** signal that a run finished.

| Event | Data |
|-------|------|
| `titles` | `short` (≤ 60 chars, Mercado Livre) and `long` (≤ 120, Shopee). Cut at the last whole word, never mid-word. |
| `description` | `chunk` — one piece of prose. Join the chunks in arrival order; nothing goes between them. |
| `dimensions` | `length_cm`, `width_cm`, `height_cm` and `source`. Either all three are present, or all three are `null` with `source: "unknown"` — never a half-filled set. |
| `objections` | `items` — three to five `{objection, answer}` pairs. |
| `done` | `{}` |
| `error` | Replaces the tail of a run that failed after it had started. Carries `status`, and no `done` follows it. |

`source` is one of `prompt` (the seller stated the size), `photo_estimate` (read from a
reference object in shot) or `unknown`. A measurement is never invented to fill the shape.

#### When it fails

A failure judged **before** the stream opens is an ordinary JSON response, because the status
line has not been sent yet:

```json
{"code":"too_many_photos","message":"Envie no máximo 5 fotos.","photo_index":null}
```

| Code | Status | Raised when |
|------|--------|-------------|
| `no_photo` | 400 | No `photos` part at all |
| `too_many_photos` | 400 | More than five |
| `unsupported_format` | 400 | The bytes are not JPEG/PNG/WebP, or contradict the declared type |
| `photo_too_large` | 413 | A photo over 5 MB |
| `provider_failed` | 502 | The model provider failed, timed out, or answered unreadably |

`photo_index` is the zero-based position of the first offending photo, or `null` when no single
photo is at fault.

The same failure **after** the stream has opened cannot change the status line, so it travels as
an `error` event carrying the status it would have been:

```text
event: error
data: {"code":"provider_failed","status":502,"message":"A geração falhou. Tente de novo em alguns instantes.","photo_index":null}
```

A failure message never carries the provider's own words — no URL, no request id, no credential.
Those go to the log; the seller sees one fixed sentence.

A run is abandoned if the titles are not in hand within 30 s, or if the whole run passes 120 s.

Further agents will be added here as they ship.

## Contract notes

- JSON in, JSON out. Errors are returned with a stable shape and an HTTP status that
  distinguishes caller mistakes (4xx) from provider or service failures (5xx).
- Responses are versioned per agent, so the app can roll forward independently.
- Every request carries a correlation id from the app so a feature can be traced
  across both services.

## Local development

Requires [uv](https://docs.astral.sh/uv/), Python 3.12+ and GNU make. On Windows, install make
with `winget install ezwinports.make`, then open a new terminal.

```bash
uv sync                          # install dependencies into .venv (also installs this project)
cp .env.example .env             # then edit; every variable is optional
make dev                         # run the API with auto-reload on port 8000
```

The service listens on <http://localhost:8000>. Check it is up:

```bash
curl http://localhost:8000/health
# {"status":"ok","version":"0.1.0","anthropic_api_key_configured":false}
```

Interactive API documentation is at <http://localhost:8000/docs>.

All commands, run from the repository root:

| Command | What it does |
|---------|--------------|
| `make` or `make help` | List every target |
| `make dev` | Run the API on port 8000 with auto-reload |
| `make test` | Run the tests with pytest |
| `make lint` | Check lint rules and formatting with ruff |
| `make typecheck` | Check types in `src` with mypy |
| `make check` | Run lint, typecheck and test, stopping at the first failure |

Run the Next.js app with its AI base URL pointed at `http://localhost:8000`.

> **The service starts with nothing configured.** No API key is needed to start it, answer
> `/health`, open `/docs`, or run the entire test suite. `/health` reports whether a key is
> present without ever calling Anthropic, so it costs nothing and never blocks on the provider.

### Configuration

All configuration comes from the environment, or from a `.env` file (git-ignored). See
[`.env.example`](.env.example).

| Variable | Default | Purpose |
|----------|---------|---------|
| `ANTHROPIC_API_KEY` | unset | Credential for the model provider. Only the model adapter needs it. |
| `CATALOG_AI_MODEL` | `claude-sonnet-5-6` | Model id used by the adapter. |
| `CATALOG_AI_CORS_ORIGINS` | unset | Comma-separated origins allowed to call this service from a browser. Unset permits **no** cross-origin request — never `*`. |
| `GEMINI_API_KEY` | unset | Credential for the **image** provider. Only the image adapter needs it. |
| `CATALOG_AI_IMAGE_MODEL` | `gemini-2.5-flash-image` | Model id used to generate images. |
| `CATALOG_AI_IMAGE_CONCURRENCY` | `3` | How many images may be generated at once. Raising it makes a run faster and a rate limit likelier. |

**Image generation is optional, and the service runs fully without it.** With `GEMINI_API_KEY`
unset, `GET /health` reports `image_generation_available: false`, the panel hides the switch,
and a request that asks for images anyway fails with `image_provider_failed` while the text
results of that same run still arrive. Nothing else in the service changes.

#### What images cost

Unlike the text half, images are billed **per image**, at roughly **US$0.039** each at the time
of writing. A default run of three is about **12 cents**; the maximum of nine is about **35
cents**, plus one more if a measurement image is produced. A failed image is retried once, so a
provider having a bad minute can double that.

This is the reason for several choices that would otherwise look over-careful: the count is
refused outside 3–9 *before* any provider call, every stand-in in the test suite raises rather
than returning a picture, and an abandoned run cancels the generations still in flight.

### Tests

```bash
make test
```

Every test passes with **no network access and no API key**. No test in `make test` ever calls
a live model: the provider is reached through a port that tests satisfy with a stand-in.

| Level | What it covers |
|-------|----------------|
| `tests/unit/` | The business rules — title fitting, format sniffing, request validation, the event order, the objection retry, the SSE encoder; settings; the import guard that enforces the layering rule |
| `tests/integration/` | The endpoint through a real HTTP round trip, and the Anthropic adapter against a stubbed SDK client |
| `tests/e2e/` | One journey per user story through the HTTP API; the `/health` journey; cross-origin behaviour |
| `tests/live/` | **Opt-in.** One real photograph through the real Claude API, and one real three-image run through the real Gemini API |

#### The live test

`tests/live/` is the one place that contacts the provider, and it is skipped unless asked for by
name — a bare `uv run pytest` reports it as skipped and costs nothing.

```bash
RUN_LIVE_TESTS=1 uv run pytest tests/live -v
```

It needs a real credential in `.env` and a photograph: put a JPEG at `tests/live/photos/frente.jpg`,
or point `LIVE_TEST_PHOTO` at one. Without either, it skips and says so. Photographs are not
committed — they are binary, they belong to whoever took them, and they would be dead weight in
every clone.

It asserts shape and range only — the event order, the title limits, the objection count, the
dimension source — never wording. A model is free to word the same product differently on two
runs; it is not free to break the contract.

`test_product_images_live.py` is the same idea for images, and **it spends about 12 cents a
run**. It decodes the bytes that actually came down the wire and checks the format, the square
size and the byte ceiling. It deliberately does *not* judge whether the product looks right:
no automated check can tell "same colour, same shape, same layer lines", so that stays a
person's job — step 5 of the feature's `quickstart.md`.

### Quality gates

All four must pass before a change is done. `make check` runs them in this order:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

### Layout

```text
src/catalog_ai/
├── domain/          # entities and business rules (no web framework, no SDKs, no I/O)
├── application/     # use cases, and ports declared as typing.Protocol
├── infrastructure/  # adapters: model provider, settings, release metadata
└── api/             # routers, wire schemas, and the single composition point
prompts/             # versioned prompt files
tests/{unit,integration,e2e,live}/
```

Dependencies point inward only. `domain` and `application` import no web framework, no provider
SDK and no I/O library — enforced automatically by `tests/unit/test_architecture.py`, not by
anyone remembering to check.

## Deployment

The service deploys to Vercel as **its own project**, separate from the storefront — not as a
Vercel Service bundled with the app. A Service shares one deployment and one rollback with the
frontend, which would undo the independent deploys this repository exists to get.

### How Vercel finds the app

Vercel detects FastAPI from the dependency declared in `pyproject.toml`, then looks for the
application in a fixed set of filenames. [`app.py`](app.py) at the root is that file: it
re-exports the ASGI app from `src/catalog_ai/api/app.py` and adds nothing of its own. There is
no `requirements.txt` — `pyproject.toml` is read directly, so the dependency list stays in one
place. `requires-python = ">=3.12"` selects the Python version, which is also Vercel's default.

[`vercel.json`](vercel.json) sets `maxDuration` to 300 s on that entrypoint. A run abandons
itself at 120 s, so this is headroom rather than a limit the service leans on: 300 s is already
the default on every plan, and the setting is here to keep the ceiling explicit if a plan or an
entrypoint ever changes.

### Variables to set on the project

| Variable | Value |
|----------|-------|
| `ANTHROPIC_API_KEY` | The real credential. |
| `CATALOG_AI_MODEL` | Optional; defaults to `claude-sonnet-5-6`. |
| `CATALOG_AI_CORS_ORIGINS` | **Required in production** — the storefront's real origins, comma-separated. |
| `GEMINI_API_KEY` | Only if images should be generated. **This is the one that bills per image.** |

`CATALOG_AI_CORS_ORIGINS` stops being optional once the panel is live: unset permits no
cross-origin request at all, so every call from the browser fails. Leaving `GEMINI_API_KEY`
unset stays a deliberate, supported state — the service still generates text, and `/health`
reports `image_generation_available: false`.

On the storefront's own project, `NEXT_PUBLIC_CATALOG_AI_URL` takes this service's origin with
no path (its client appends `/v1/product-content` itself), and `NEXT_PUBLIC_AI_PANEL_DISABLED`
has to be cleared before the panel appears at all.

### Open: the endpoint is unauthenticated

The storefront panel calls this service straight from the browser, so the URL ships inside the
app's JavaScript and `POST /v1/product-content` can be called by anyone who reads it. Every
call spends money. CORS does not prevent that — it restrains browsers on other origins and
nothing else. Closing it changes [`contracts/product-content.md`](contracts/product-content.md)
and both repositories, so it is tracked as its own work item instead of riding along with the
deployment config.

## Status

Running, with its first AI feature shipped. The skeleton is in place — layered structure,
environment-driven configuration, `GET /health`, a model-provider port with a Claude adapter
behind it, and the quality gates green — and `POST /v1/product-content` runs on top of it,
fulfilling [`contracts/product-content.md`](contracts/product-content.md) and feeding the
storefront's seller panel.
