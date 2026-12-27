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

### 1. Listing copy from a product photo (first agent)

Given a product photo, generate listing copy: title, description, key features /
bullet points, and suggested tags or category.

- **Input:** an image (URL or upload) plus optional hints — category, tone, language,
  target marketplace.
- **Output:** structured JSON, validated against a schema before it is returned.
- **Notes:** the image is processed in-flight; this service does not keep a copy.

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

### Tests

```bash
make test
```

Five tests across three levels, all of which pass with **no network access and no API key**.
No test ever calls a live model: the provider is reached through a port that tests satisfy with
a stand-in.

| Level | What it covers |
|-------|----------------|
| `tests/unit/` | Settings resolution; the import guard that enforces the layering rule |
| `tests/integration/` | The use case crossing the model-provider boundary through its port |
| `tests/e2e/` | The `/health` journey; cross-origin behaviour |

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
tests/{unit,integration,e2e}/
```

Dependencies point inward only. `domain` and `application` import no web framework, no provider
SDK and no I/O library — enforced automatically by `tests/unit/test_architecture.py`, not by
anyone remembering to check.

## Status

Early, but running. The skeleton is in place: layered structure, environment-driven
configuration, `GET /health`, a model-provider port with a Claude adapter behind it, and the
quality gates green. No AI feature has shipped yet; the first one is listing copy from a product
photo.
