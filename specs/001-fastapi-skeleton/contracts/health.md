# Contract: `GET /health`

**Feature**: `specs/001-fastapi-skeleton` | **Date**: 2026-12-27

The only endpoint this feature exposes. Consumed by the storefront and by any uptime check.

---

## Request

```http
GET /health HTTP/1.1
Host: localhost:8000
```

- No authentication (clarified: caller authentication is a later issue; this endpoint is publicly
  reachable — FR-020).
- No parameters, no body, no required headers.
- `Origin` is optional and affects only the CORS response headers, never the status or the body.

## Response — `200 OK`

```json
{
  "status": "ok",
  "version": "0.1.0",
  "anthropic_api_key_configured": true
}
```

| Field | Type | Always present | Meaning |
|-------|------|----------------|---------|
| `status` | `string` — always `"ok"` | yes | The process is up and answering. |
| `version` | `string` | yes | The release answering this request, read from `pyproject.toml` via installed distribution metadata. Non-empty. |
| `anthropic_api_key_configured` | `boolean` | yes | Whether the provider credential is present in configuration. **Presence only.** |

Exactly these three keys. No nesting, no `checks` array, no additional field (FR-003a). A consumer
may assert on all three top-level keys and on nothing else existing.

### Guarantees

- **Always `200` while the process is up**, with or without a credential configured. A missing
  credential yields `anthropic_api_key_configured: false`, not an error status — the service must
  remain startable and probe-able with no credential (FR-013, "credential absent" edge case).
- **No provider contact.** Answering this request makes zero calls to the Anthropic API, under every
  configuration (FR-004). The flag is read from configuration; no client is constructed.
- **No secret disclosed.** Neither the credential value nor any fragment of it, nor any other secret,
  appears in the response (FR-005). This is what makes the endpoint safe to leave public.
- **No credential validation.** A present-but-invalid credential reports `true`. Validating it would
  require calling the provider, which is forbidden here. Out of scope by design.

### Status codes

| Code | When |
|------|------|
| `200` | The process is up. The only success case, and in practice the only case. |
| — | No `4xx` is defined: there is no input to get wrong. No `5xx` is defined: if the process cannot answer, it is not answering at all, and that is what the probe detects. |

---

## CORS behaviour

Governed by `CATALOG_AI_CORS_ORIGINS` (comma-separated). **Read research R4 before writing or
changing a test against this** — the discriminator is the response *header*, not the status code.

| Scenario | Request `Origin` | Response status | `access-control-allow-origin` |
|----------|------------------|-----------------|-------------------------------|
| Origin on the allowed list | `http://localhost:3000` | `200` | `http://localhost:3000` |
| Origin not on the list | `http://evil.example` | `200` | **absent** |
| List unset or empty | any | `200` | **absent** (permit nothing — never `*`) |
| No `Origin` header at all | — | `200` | absent (not a cross-origin request) |

A disallowed origin still receives `200` and the normal body. CORS is advisory: the server labels the
response and the **browser** refuses to hand the body to the page. Any test asserting that a
disallowed origin gets a non-`200` is testing something the specification does not promise and will
fail against a correct implementation.

The list is changed by environment and restart only, never by a source edit (FR-018).

---

## Interactive documentation

The endpoint appears in the service's generated OpenAPI document and is listed on the interactive
documentation page at `/docs` (FR-006, AC 10), with its response schema derived from
`HealthResponse`.

---

## Example calls

```bash
# Plain probe
curl -s http://localhost:8000/health

# Allowed origin — expect access-control-allow-origin in the headers
curl -s -i -H "Origin: http://localhost:3000" http://localhost:8000/health

# Unlisted origin — expect 200, and NO access-control-allow-origin header
curl -s -i -H "Origin: http://evil.example" http://localhost:8000/health
```
