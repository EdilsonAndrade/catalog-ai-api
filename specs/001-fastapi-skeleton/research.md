# Phase 0 Research: Running Service Skeleton for the AI Service

**Feature**: `specs/001-fastapi-skeleton` | **Date**: 2026-12-27

All five specification-level unknowns were settled in `/speckit.clarify` and are recorded in the
spec's Clarifications section. This document resolves the remaining *technical* unknowns — the
"how" questions the plan depends on — and records what was verified on this machine rather than
assumed.

## Environment verified

| Item | Value | How verified |
|------|-------|--------------|
| `uv` | 0.11.26 | `uv --version` |
| Python (default) | 3.13.5 | `python --version` |
| Python (also present) | 3.14.5 | `py -3 --version` |
| Storefront dev command | `next dev` | `../voxelasduo-app/package.json` |
| Storefront dev origin | `http://localhost:3000` | `next dev` default port, no override in the storefront's scripts |

---

## R1: Reading the release identifier from `pyproject.toml` at runtime

**Decision**: `importlib.metadata.version("catalog-ai")` from the standard library.

**Rationale**: The pre-settled decision is that the version comes from `pyproject.toml` and from
nowhere else. `importlib.metadata` reads the version from the *installed distribution's* metadata,
which `uv` generates from `pyproject.toml`. There is therefore exactly one place a human edits the
version, and no second copy to drift. It needs no dependency and no file parsing, and it keeps
working once the service is packaged for deployment, where `pyproject.toml` may not be shipped
alongside the code at all.

**Operational requirement this creates**: the project must be installed into the environment, not
merely on `sys.path`. `uv sync` installs the project itself, and `uv run` executes inside that
environment, so the documented workflow satisfies this. A bare `python -m catalog_ai` from an
uninstalled checkout would raise `PackageNotFoundError`. The adapter for this is to let that error
surface loudly at import time rather than papering over it with a fallback string — a silent
`"0.0.0"` fallback would defeat the whole point of a single source of truth.

**Alternatives considered**:
- *Parse `pyproject.toml` with `tomllib`*: also standard library, but reads a file that is not
  guaranteed to exist next to installed code, and needs path-walking logic to find the repository
  root. More code, more failure modes, no benefit.
- *`__version__` constant in `__init__.py`*: explicitly ruled out by the pre-settled decision, and
  creates the duplicate the decision exists to prevent.
- *Version from an environment variable*: explicitly ruled out by the pre-settled decision.

---

## R2: Loading a list of allowed origins from one environment variable

**Decision**: Declare the setting as a **plain `str`** holding a comma-separated list, and expose
the parsed sequence through a derived property on the settings object.

**Rationale**: This is the one genuinely counter-intuitive corner of `pydantic-settings`. For a
field typed `list[str]`, `pydantic-settings` attempts to **JSON-decode the environment variable
before any validator runs**. So `CATALOG_AI_CORS_ORIGINS=http://localhost:3000` raises a JSON
decode error, and a `field_validator(mode="before")` does *not* rescue it — the decode happens
earlier in the pipeline. Writing `["http://localhost:3000"]` into `.env.example` would work but is
hostile to the human who has to edit it.

Taking the value as a `str` sidesteps the decoding pipeline entirely, keeps `.env.example` readable
(`CATALOG_AI_CORS_ORIGINS=http://localhost:3000,http://localhost:3001`), and puts the parsing in one
small, directly testable place. The parsing rule is also the skeleton's only real piece of logic,
which makes it the natural subject for the single unit test (see R6).

**Parsing rule**: split on `,`, strip surrounding whitespace from each entry, discard empty entries.
An unset or empty variable therefore yields an empty sequence, which is exactly the FR-014
behaviour — the service starts and permits no cross-origin request.

**Alternatives considered**:
- *`Annotated[list[str], NoDecode]` plus a validator*: the modern, purpose-built answer, and it
  reads well. Rejected only because it pins behaviour to a `pydantic-settings` version whose
  presence is not yet verified in this project's lockfile; the `str` + property approach is
  version-proof and costs about three lines. Worth revisiting once the lockfile exists.
- *A JSON-encoded environment variable*: works natively, but makes `.env.example` unpleasant to
  edit by hand, which works against the "install from the README alone" success criterion.
- *One variable per origin* (`CORS_ORIGIN_1`, `CORS_ORIGIN_2`): avoids parsing but caps the list at
  whatever the code enumerates, and reads badly.

---

## R3: Proving `/health` never calls the provider

**Decision**: Resolve the credential-configured flag from settings only, and in the end-to-end test
override the model-provider dependency with a stand-in that **raises if any method is called**.

**Rationale**: FR-004 is a negative requirement, and negative requirements are only meaningfully
tested by making the forbidden thing loud. A stand-in that records calls and is then asserted
against is weaker: it passes just as happily if the test forgot to assert. A stand-in that raises on
contact turns any accidental provider call into a failing test with a stack trace pointing at the
caller. The flag itself is a presence check on configuration — no client is constructed and no
request is made — so the correct behaviour is also the trivial one.

This also means the route handler must not depend on the provider port at all. Keeping `/health`
free of that dependency is the structural guarantee; the raising stand-in is the regression test
that keeps a future edit from quietly adding one.

**Alternatives considered**:
- *Block network access at the test-suite level* (e.g. a socket-blocking fixture): catches more, but
  is a blunt instrument that also breaks the local HTTP transport the end-to-end test itself uses,
  and would need per-test exemptions.
- *Assert on a call counter*: silently passes if the assertion is omitted or weakened.

---

## R4: Verifying CORS behaviour correctly

**Decision**: Assert on the **`access-control-allow-origin` response header**, not on the response
status code.

**Rationale**: This is the trap that makes naive CORS tests meaningless. CORS is advisory: the
*server* labels the response and the *browser* enforces the label. A simple `GET` carrying a
disallowed `Origin` header still returns `200 OK` with its normal body — the middleware simply omits
the `access-control-allow-origin` header, and the browser is what refuses to hand the body to the
page. A test asserting "disallowed origin gets a non-200" would fail against a perfectly correct
implementation, and a test asserting "allowed origin gets 200" passes even with CORS entirely
absent.

So the discriminator for FR-017 is header presence and value:

- Request with `Origin: http://localhost:3000` (on the list) → response carries
  `access-control-allow-origin: http://localhost:3000`.
- Request with `Origin: http://evil.example` (not on the list) → response carries **no**
  `access-control-allow-origin` header.

**Alternatives considered**:
- *Assert on status codes*: wrong for the reason above. Recorded here explicitly so nobody
  "simplifies" the test into uselessness later.
- *Drive a real browser*: Playwright would genuinely enforce CORS, but the constitution reserves
  Playwright for stories with a UI, and this is far too much machinery for one header.

---

## R5: The provider adapter

**Decision**: Depend on the official `anthropic` package, and construct the client **lazily on first
use** rather than at import or at adapter construction.

**Rationale**: The clarification settled that the client library is a declared dependency now and
that the adapter genuinely calls it (FR-009a), so the first real feature inherits a working path
rather than a placeholder to rewrite. Lazy construction is what keeps that compatible with
everything else here: the module can be imported, the application can start, and the whole test
suite can run with no credential present. Constructing the client eagerly would make importing the
adapter a credential-dependent operation and would undermine the "starts without a credential" edge
case.

The adapter's one method maps the port's single operation — prompt in, text out (FR-019) — onto a
messages request against the configured model, and extracts the text from the returned content.
Output parsing into validated structured shapes is deliberately absent; Principle III's parsing
obligation attaches to the first feature that actually returns structure, and inventing a shape here
would be scaffolding nobody asked for.

**Alternatives considered**:
- *No SDK, adapter raises*: rejected in clarification — leaves AC 5's "Claude adapter" a shell and
  proves nothing about the real path.
- *Call the HTTP API directly with `httpx`*: avoids a dependency, but reimplements authentication,
  retries and response shapes that the official client already handles, against Principle IV's
  "simplest design".
- *Eager client construction*: simpler to read, but couples import to configuration.

---

## R6: The test suite — five tests across three levels

**Status**: originally a tension between AC 7's "exactly one test per level" and Principle II's
"every user story gets an end-to-end test". **Resolved by the human on 2026-12-27**: AC 7 is amended
to **"at least one test per level"**, an automated import guard is added for the layering rule, and
the cross-origin story gets its own end-to-end test. Both deviations the plan had been tracking are
closed. The reasoning below reflects the amended criteria.

**Decision**: Five automated tests — two unit, one integration, two end-to-end — each defending a
stated requirement, and none added for symmetry.

| Level | Test | Subject | Requirement defended |
|-------|------|---------|----------------------|
| Unit | `tests/unit/test_settings.py` | Settings resolution: model default applied when unset, origins parsed from the comma-separated form, credential presence flagged | FR-013, FR-014 |
| Unit | `tests/unit/test_architecture.py` | Import guard: no forbidden import appears in `domain/` or `application/` | FR-008, FR-008a, AC 2 |
| Integration | `tests/integration/test_generate_text.py` | The use case reaching the provider through the port, satisfied by a stand-in | FR-010, FR-022 |
| End-to-end | `tests/e2e/test_health.py` | The `GET /health` journey: three flat fields, release value, credential flag, no provider contact | US1, FR-001→FR-006 |
| End-to-end | `tests/e2e/test_cors.py` | Cross-origin headers: allowed origin, unlisted origin, unset list | US3, FR-014, FR-017 |

**Why each story does or does not get an end-to-end test**:

- **US1 (status endpoint)** — has an HTTP journey, gets `test_health.py`.
- **US3 (cross-origin access)** — has an HTTP journey of its own and now gets `test_cors.py`. It
  could have ridden inside the status test as extra assertions, but a separate test is honest about
  what it defends, keeps US3 independently deliverable, and makes a CORS regression name itself in
  the failure output instead of appearing as "the health test broke".
- **US2 (test offline without a provider)** — not a journey; a property of the suite. Satisfied by
  the suite existing and passing with no network and no credential, which is what running it proves.
  An end-to-end test asserting "the suite runs offline" would be circular.
- **US4 (install from the README)** — documentation, verified by a human following the manual flow.
  No automated test can honestly assert that prose is followable.

So Principle II is met for every story that can meaningfully have an end-to-end test, and the two
that cannot are reasoned about rather than papered over with tests that assert nothing.

### How the import guard works

**Decision**: Parse the source of `src/catalog_ai/domain/` and `src/catalog_ai/application/` with the
standard library's `ast` module, walk every `Import` and `ImportFrom` node, and fail if any resolves
to a forbidden top-level module.

**Rationale**: Reading the source is what makes the guard trustworthy. The tempting alternative —
import the layers and inspect `sys.modules` — only catches what a test run happens to execute, so a
forbidden import in a module no test touches would pass silently. `ast` sees every import statement
whether or not it ever runs, including one inside a function body. It needs no dependency, which
matters under Principle IV, and it is about ten lines.

The forbidden set is the layers' stated prohibitions: `fastapi`, `starlette`, `anthropic`, `httpx`,
`requests`, plus `os` and `pathlib` as I/O proxies. Comparison is on the **top-level** module name,
so `fastapi.responses` is caught by matching `fastapi`. The guard asserts on a discovered set of
violations rather than a boolean, so a failure names the offending file and module instead of merely
reporting that something, somewhere, is wrong.

The guard also checks imports **between our own layers**, by allowlist: `domain` may import only from
`domain`, and `application` only from `domain` and `application`. Relative imports are resolved to
their absolute name first, so `from ...infrastructure import x` is refused exactly like
`from catalog_ai.infrastructure import x`.

**Alternatives considered**:
- *`import-linter`*: purpose-built and more expressive, with contracts declared in configuration.
  Rejected under Principle IV — a new dependency to replace ten lines of standard library, for a
  codebase with four layers and no plans for a fifth. Worth revisiting if the layer graph ever grows
  complicated enough to be worth declaring.
- *Inspect `sys.modules` after importing the layers*: cheaper to write, but silently misses imports
  in unexercised modules, which is precisely the regression the guard exists to catch.
- *Review and a `grep` in the manual flow*: what the plan proposed before this was approved. Relies
  on human attention every time, for a rule that should hold automatically from the first commit.

---

## R7: `mypy --strict` over FastAPI dependency injection and a `Protocol` port

**Decision**: Type the port as a `typing.Protocol`, annotate every route and dependency function
fully, and expect a clean `--strict` run with no `Any` and no `type: ignore`.

**Rationale**: `--strict` requires every function to be annotated, which is the main cost on route
handlers and dependency providers — paid once, in a small codebase. The port being a `Protocol`
rather than an abstract base class means the adapter and the stand-in both satisfy it structurally,
with no inheritance and therefore no import from `application` into test code beyond the type
itself. FastAPI's own types are complete enough that `Annotated[Port, Depends(provider)]` checks
cleanly.

The constitution permits `Any` and `type: ignore` only with a comment explaining why. The plan's
position is that this feature needs neither, and that reaching for either is a signal to reconsider
the design instead.

**Alternatives considered**:
- *Abstract base class for the port*: explicitly contrary to Principle I, which names
  `typing.Protocol`, and forces test stand-ins to inherit from application code.
- *Relaxing to non-strict `mypy`*: contrary to Principle IV and to AC 8.

---

## Open questions carried into implementation

None. The one decision previously deferred to the human — whether to add an automated import guard at
the cost of a second test at one level — was approved on 2026-12-27, along with giving the
cross-origin story its own end-to-end test. See R6.
