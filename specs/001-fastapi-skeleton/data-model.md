# Phase 1 Data Model: Running Service Skeleton for the AI Service

**Feature**: `specs/001-fastapi-skeleton` | **Date**: 2026-12-27

This feature owns no persisted data. The service is stateless with respect to product data and never
writes to the storefront's database. Everything below lives in memory for the duration of a process
or a request.

---

## ServiceStatus — `domain/service_status.py`

The business-rule representation of "what is true about this service right now". Lives in `domain`
because it is the one thing this feature actually models; imports `pydantic` only, and no web
framework, SDK or I/O library.

| Field | Type | Meaning |
|-------|------|---------|
| `status` | `Literal["ok"]` | Process liveness. Constrained to one value deliberately: if the process can build this object and answer, it is up. A free-form `str` would invite a "degraded" value that nothing in this feature can compute. |
| `release` | `str` | The release identifier answering this request, read from installed distribution metadata (research R1). Never written by hand. |
| `provider_credential_configured` | `bool` | Whether the model-provider credential is present in configuration. **Presence only** — never validated against the provider (FR-004). |

**Rules:**
- `release` MUST be non-empty. An empty release means the metadata read failed, which should surface
  as an error rather than as a successful status reporting nothing.
- `provider_credential_configured` is derived from configuration alone. No code path may set it from
  a provider response — that would be FR-004's violation wearing a disguise.
- The entity carries no credential value, no provider data and no configuration beyond these three
  facts.

**Lifecycle**: constructed per request, discarded with the response. No persistence, no transitions.

---

## Settings — `infrastructure/settings.py`

The resolved configuration, assembled from the environment through `pydantic-settings`. In
`infrastructure` because reading the environment is reaching outside the process (plan, Structure
Decision 1).

| Field | Env variable | Type | Default | Notes |
|-------|--------------|------|---------|-------|
| `anthropic_api_key` | `ANTHROPIC_API_KEY` | `SecretStr \| None` | `None` | `SecretStr` so an accidental log or repr prints `**********` rather than the key. Optional by design — the service MUST start without it (FR-013, and the "credential absent" edge case). |
| `model` | `CATALOG_AI_MODEL` | `str` | `"claude-sonnet-5-6"` | Pre-settled default, overridable. |
| `cors_origins` | `CATALOG_AI_CORS_ORIGINS` | `str` | `""` | A **comma-separated string**, not a `list`. See research R2 for why: `pydantic-settings` JSON-decodes `list` fields before any validator runs, so a plain `list[str]` would reject `http://localhost:3000`. |

**Derived property:**

| Property | Type | Rule |
|----------|------|------|
| `cors_origin_list` | `tuple[str, ...]` | Split `cors_origins` on `,`, strip whitespace from each entry, discard empties. Unset or empty yields `()`. |
| `provider_credential_configured` | `bool` | `True` when `anthropic_api_key` is set and its secret value is non-empty. A key set to the empty string counts as absent — otherwise `ANTHROPIC_API_KEY=` in a `.env` would report a credential that cannot work. |

**Rules:**
- Loaded from the process environment and from `.env` when present; `.env` is git-ignored (already
  covered by the existing `.gitignore` entry `.env*`, verified).
- `()` from `cors_origin_list` means **no cross-origin request is permitted** — never "permit all"
  and never a hardcoded fallback origin (FR-014).
- No field value may be written to a log or a response. Only the derived boolean leaves the process.

---

## LlmPort — `application/ports.py`

Not data, but the contract the data crosses. A `typing.Protocol` in `application`, satisfied
structurally — the adapter and the test stand-ins implement it without importing or inheriting from
anything beyond the type.

| Operation | Signature | Notes |
|-----------|-----------|-------|
| `generate_text` | `(prompt: str) -> str` | The single operation (FR-019). Prompt in, text out. No structured-output variant, no streaming, no tool use — each attaches to the feature that needs it. |

**Implementations:**

| Implementation | Where | Purpose |
|----------------|-------|---------|
| `AnthropicLlm` | `infrastructure/anthropic_llm.py` | The real adapter. Lazy client construction, so import and startup need no credential (research R5). Unexercised by the automated suite. |
| `RaisingLlm` | `tests/fakes.py` | Raises on any call. Used by the end-to-end tests to prove `/health` never touches the provider (research R3). |
| `StubLlm` | `tests/fakes.py` | Returns a canned string. Used by the integration test to prove the substitution works. |

The port being a `Protocol` is what keeps both stand-ins free of any inheritance from `application`,
and the import guard (`tests/unit/test_architecture.py`) is what keeps `ports.py` itself importing
nothing but `typing`.

---

## HealthResponse — `api/schemas.py`

The wire shape of `ServiceStatus`. Separate from the entity so the HTTP contract can change
independently of the business-rule representation, which is the whole point of keeping `domain` free
of the API layer.

```json
{
  "status": "ok",
  "version": "0.1.0",
  "anthropic_api_key_configured": true
}
```

Three flat fields, no nesting, no array, nothing further (FR-003a). Note that the entity's `release`
surfaces as `version` on the wire — the external name the storefront and any uptime check assert on.
The full contract, including the CORS header behaviour, is in [contracts/health.md](./contracts/health.md).
