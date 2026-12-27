# VoxelasDuo API

AI service for the **Voxelas** app.

This repository hosts the app's AI agents. It is a separate service from the Voxelas
Next.js app: the Next.js API keeps owning the database and all business logic, and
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
Voxelas app (Next.js)
  ├── owns: Postgres / schema / migrations
  ├── owns: auth, sessions, permissions, billing
  └── calls ──► VoxelasDuo API (this service)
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

Not scaffolded yet. The intended setup:

```bash
cp .env.example .env   # provider keys + the shared service secret
npm install
npm run dev
```

Run the Next.js app pointing its AI base URL at this service's local address.

## Status

Early. The repository is being set up around the first agent (listing copy from a
product photo).
