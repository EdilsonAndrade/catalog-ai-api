# Manual Test Flow: Running Service Skeleton for the AI Service

**Feature**: `specs/001-fastapi-skeleton` | **Date**: 2026-12-27

Constitution Principle V: the feature is done only after a human runs this flow and confirms the
result. Every step states the command and what you should see. Run it from the repository root on the
`feat/EDI-157-fastapi-skeleton` branch **after** implementation, not before — nothing below exists yet.

## Prerequisites

| Item | Required | Notes |
|------|----------|-------|
| `uv` | yes | 0.11.26 verified on this machine (`uv --version`) |
| Python 3.12+ | yes | 3.13.5 present; `uv` will provision if needed |
| An Anthropic API key | **no** | Steps 1–8 run entirely without one. Only step 9 (optional) uses it. |
| Network access | **no** | The whole automated suite runs offline, which is step 5's point. |
| The storefront app | no | Its dev origin (`http://localhost:3000`) is used as test data, but the app itself need not be running. |

## Test data

```bash
# .env for this flow — placeholders only, no real secret
CATALOG_AI_CORS_ORIGINS=http://localhost:3000
# ANTHROPIC_API_KEY deliberately left unset for steps 1-6
```

Disallowed origin used below: `http://evil.example` (any origin not in the list above works).

---

## Steps

### 1. Install from a clean state

```bash
uv sync
```

**Expected**: resolves and installs without error, creating `.venv/`. `uv.lock` already exists and is
committed — it should **not** change. If it does, the lockfile was not committed properly.

### 2. Start the service with no credential configured

```bash
cp .env.example .env     # then set CATALOG_AI_CORS_ORIGINS as under "Test data"
uv run uvicorn catalog_ai.api.app:app --reload
```

**Expected**: the service starts and serves on `http://localhost:8000`. **It must not fail or warn
fatally about the missing API key** — a skeleton that cannot boot without a paid credential cannot be
onboarded. Leave it running for steps 3–7.

### 3. Probe the status endpoint

```bash
curl -s http://localhost:8000/health
```

**Expected**: `200` with exactly three fields and nothing else:

```json
{"status":"ok","version":"0.1.0","anthropic_api_key_configured":false}
```

Check specifically: `version` matches the `version` in `pyproject.toml` — and that no second place in
the codebase declares a version (`grep -rn "0\.1\.0" --include=*.py src/` should find nothing).
`anthropic_api_key_configured` is `false`, because no key is set.

### 4. Confirm the credential flag flips — and still makes no provider call

Stop the service, then:

```bash
ANTHROPIC_API_KEY=sk-ant-placeholder-not-a-real-key uv run uvicorn catalog_ai.api.app:app
curl -s http://localhost:8000/health
```

**Expected**: `anthropic_api_key_configured` is now `true`, and the response is still immediate. The
key above is deliberately invalid — if the response still succeeds instantly, nothing validated it
against Anthropic, which is exactly FR-004. **A slow response or an error here means the endpoint is
calling the provider and the criterion has failed.** Stop the service and restart it without the key
for the remaining steps.

### 5. Run the automated suite offline

```bash
uv run pytest -v
```

**Expected**: five tests, all passing — two from `tests/unit/` (settings behaviour and the import
guard), one from `tests/integration/`, two from `tests/e2e/` (health and CORS). Disconnect your
network first if you want the stronger version of this check; it should make no difference. No test
may be skipped, and no provider call may appear.

### 6. Check cross-origin behaviour

With `CATALOG_AI_CORS_ORIGINS=http://localhost:3000` and the service running:

```bash
# Allowed origin
curl -s -i -H "Origin: http://localhost:3000" http://localhost:8000/health | grep -i access-control-allow-origin

# Unlisted origin
curl -s -i -H "Origin: http://evil.example" http://localhost:8000/health | grep -i access-control-allow-origin
```

**Expected**: the first prints `access-control-allow-origin: http://localhost:3000`. The second
prints **nothing** — no such header.

> Both requests return `200` with a normal body. That is correct and is not a failure: CORS is
> advisory, and the browser, not the server, refuses the body. Judge this step on the header alone
> (research R4).

Then restart with the variable unset and repeat the first command: the header must be **absent**, and
must never be `*`.

### 7. Check the interactive documentation

Open `http://localhost:8000/docs` in a browser.

**Expected**: the page loads and lists `GET /health`, with its three-field response schema. (AC 10.)

### 8. Confirm the layering guard actually guards

The layering rule is enforced automatically by `tests/unit/test_architecture.py` (FR-008a), so you do
not need to inspect imports by hand. What is worth confirming once is that the guard *works* — a test
that has never been seen fail is not known to work:

```bash
# Break it on purpose
echo "import fastapi" >> src/catalog_ai/application/ports.py
uv run pytest tests/unit/test_architecture.py
```

**Expected**: the test **fails**, and the failure output **names `ports.py` and `fastapi`** rather
than just reporting that something is wrong. Then undo it:

```bash
git checkout src/catalog_ai/application/ports.py
uv run pytest tests/unit/test_architecture.py
```

**Expected**: passes again. (This is SC-009.) While here, confirm `prompts/` is tracked:
`git ls-files prompts/` prints `prompts/.gitkeep`.

### 9. Exercise the real adapter *(optional, costs money, needs a real key)*

Skip unless you want to confirm the provider path genuinely works. The adapter is intentionally
unexercised by the automated suite.

```bash
ANTHROPIC_API_KEY=<your real key> uv run python -c "
from catalog_ai.infrastructure.settings import Settings
from catalog_ai.infrastructure.anthropic_llm import AnthropicLlm
print(AnthropicLlm(Settings()).generate_text('Reply with the single word: ready'))
"
```

**Expected**: a short reply from the model. Confirms the adapter, the lazy client and the configured
model id all work. **Nothing in the automated suite depends on this step.**

### 10. Verify the README is actually followable

Read `README.md` and follow its install/run/test section verbatim on a fresh clone
(`git clone . /tmp/catalog-ai-check` or equivalent).

**Expected**: every command works as written; the service starts; the tests pass. The README contains
**no** `npm install` or `npm run dev` — those belong to the storefront, not here. (AC 9, AC 24.)

---

## Quality gates

All four must pass. Run them together:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

**Expected**: all four clean. No test skipped, disabled or weakened to get there; no `# type: ignore`
without a comment explaining why (the plan's position is that this feature needs none at all).

---

## Sign-off checklist

- [ ] Service starts with no credential configured (step 2)
- [ ] `/health` returns the three flat fields, version matching `pyproject.toml` (step 3)
- [ ] Credential flag reflects configuration, with no provider call (step 4)
- [ ] Five tests pass offline across the three levels (step 5)
- [ ] Allowed origin gets the header; unlisted origin does not; unset list permits nothing (step 6)
- [ ] `/docs` lists the health endpoint (step 7)
- [ ] The layering guard fails when deliberately broken, and names the offender; `prompts/` tracked (step 8)
- [ ] README followable on a fresh clone, with no npm instructions (step 10)
- [ ] All four quality gates green

**No known gaps.** The two previously tracked deviations were closed on 2026-12-27: the layering rule
now has an automated guard, and the cross-origin story has its own end-to-end test. The steps above
that remain manual are the ones no automated test can honestly assert — that the service starts from
a clean state, that `/docs` renders, that the README is followable, and that the real adapter works
against the live provider.

---

## Validation run — 2026-12-27

Recorded by the agent at the end of `/speckit.implement`. **This is not sign-off.** Step 9 was
deliberately not run, and the final judgement is yours.

| Step | Result | Evidence |
|------|--------|----------|
| 1. Install | ✅ pass | `uv sync` resolved and installed; `uv.lock` committed to the working tree |
| 2. Start with no credential | ✅ pass | Service started and served on port 8000 with no key configured; no fatal warning |
| 3. Probe `/health` | ✅ pass | `{"status":"ok","version":"0.1.0","anthropic_api_key_configured":...}`; `version` matches `pyproject.toml`; no version literal anywhere in `src/*.py` |
| 4. Credential flag flips | ✅ pass | Reported `true` against this repo's existing `.env` and `false` with nothing set, in both cases answering instantly — so nothing validated the key against Anthropic |
| 5. Suite offline | ✅ pass | 5 passed; 2 unit, 1 integration, 2 e2e; no provider call (the e2e tests are wired to `RaisingLlm`, which fails on contact) |
| 6. Cross-origin | ✅ pass | Allowed origin returned `access-control-allow-origin: http://localhost:3000`; unlisted origin returned `200` with **no** such header; unset list permitted nothing |
| 7. `/docs` | ✅ pass | `HTTP 200`, Swagger UI served, `/health` present in `/openapi.json` with summary "Service status" |
| 8. Guard fires | ✅ pass | Adding `import fastapi` to `application/ports.py` failed the guard with `application\ports.py imports 'fastapi'`; removing it restored green |
| 9. Live provider call | ⏭️ **not run** | Costs money and needs a real key. Left for you — the adapter is deliberately unexercised by the suite, so this is the only thing that confirms the real provider path. |
| 10. README on a fresh checkout | ✅ pass | Verified against a clean copy of the tree with no `.env`: `uv sync`, `uv run pytest` (5 passed), service started, documented `curl` returned exactly the body the README shows, `/docs` returned `200`. No npm instruction remains. |
| Quality gates | ✅ pass | `ruff check` clean; `ruff format --check` 67 files formatted; `mypy src` clean over 18 files (strict, no `Any`, no `type: ignore`); `pytest` 5 passed |

### Two things worth knowing

1. **The fresh-checkout check earned its place.** It caught `tests/e2e/test_cors.py` being
   unformatted — the file was created after the previous full gate run, and only `pytest` had been
   re-run since. Fixed with `uv run ruff format`, and the gates were re-run clean afterwards. Had
   step 10 been skipped, that would have shipped.

2. **CORS was implemented before its test.** `app.py` was written in Phase 3 and already included
   the middleware, so `test_cors.py` passed the moment it was written rather than failing first. To
   recover the guarantee that fail-first exists to provide, the middleware was temporarily set to
   `allow_origins=["*"]` and the test was confirmed to fail — catching `evil.example` being
   permitted — then restored. The test discriminates; the order of work just wasn't ideal.
