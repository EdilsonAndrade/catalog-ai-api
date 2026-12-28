# Research: Product Content Contract and Seller AI Content Panel

**Feature**: `specs/002-product-content-contract` | **Date**: 2026-12-28
**Phase**: 0 — resolve every unknown before design

All five `/speckit.clarify` answers are already recorded in the spec's Clarifications section and are
not repeated as research here. This file covers what had to be established by reading the two
repositories and by weighing options the clarifications left open.

---

## R-001: Where the panel and its fields already live

**Decision**: The panel attaches to `components/admin/ProdutoForm.tsx` in `../voxelasduo-app`, the
existing admin product form used by both `app/admin/(painel)/produtos/novo` and
`app/admin/(painel)/produtos/[id]/editar`.

**Rationale**: That file already holds every field "Apply to product" must fill, so no new screen or
route is needed and the panel can be mounted once and work for create and edit alike.

**What was found** (read from the frontend repository):

| Spec concept | Existing field in `ProdutoForm.tsx` | Note |
|---|---|---|
| Short title (60) | `valores.nome` | Already has `NOME_LIMITE_MERCADO_LIVRE = 60` and a live `nome.length/60` counter at line 863 |
| Long title (120) | **added by this feature** | No field existed; R-002 adds an optional one |
| Description | `valores.descricao` | Plain textarea |
| Length | `valores.embalagemEnvio.comprimentoCm` | String field, `inputMode="decimal"` |
| Width | `valores.embalagemEnvio.larguraCm` | idem |
| Height | `valores.embalagemEnvio.alturaCm` | idem |

The form is 1,962 lines and the codebase is Portuguese-named. The panel follows that convention for
component and field names, and keeps the contract's `snake_case` wire names only at the client
boundary.

**Alternatives considered**: a new standalone page for AI generation — rejected, the seller would
have to leave the product they are editing and "Apply to product" would have nowhere to apply to.

---

## R-002: Giving the long title a field of its own

**Decision**: Add an **optional** `tituloShopee?: string` to the `Produto` record with a
`LIMITE_TITULO_SHOPEE = 120` constant, surface it as a separate field in the product form with a live
counter, and have "Apply to product" fill it alongside the other three. No migration, no backfill:
absent means "not filled".

**How this decision was reached**: the first version of this plan kept the long title panel-only with
a copy control, because adding a persisted field looked like the "any change to how products are
persisted" that the spec put out of scope. That was raised as an open decision rather than assumed,
and the product owner resolved it the other way — the field is wanted, and the spec's Out of Scope
section was narrowed to carve out this one field (FR-031 to FR-036). The copy-control design is
superseded.

**Rationale**: Without a field, a 120-character title generated for Shopee is produced and then
thrown away on every run — the seller would have to paste it somewhere outside the system, which is
the manual work this feature exists to remove. One optional field is also the smallest possible
persistence change: MongoDB documents without the key simply do not have it, so nothing needs
rewriting and no existing product is touched.

**The precedent this follows**: the product record already does exactly this. `MetaCatalogoProduto`
(EDI-109) carries an optional `titulo?` for Facebook/Instagram that falls back to `nome` when absent,
with a `LIMITE_TITULO_META = 200` constant in `lib/models/produto.ts`, a resolver in
`lib/produtos/textosMeta.ts` with its own tests, and a length check in `lib/produtos/validation.ts`.
`fichaTecnica`, `embalagemEnvio`, `precosCanais` and `taxasCanais` are all optional fields added the
same way, each documented with `ausente = ...` and its issue id, none with a migration. The Shopee
title is the same shape of change by the same route, so it carries no novel risk.

**Shape**:

```ts
// lib/models/produto.ts
/** Limite de título da Shopee. */
export const LIMITE_TITULO_SHOPEE = 120;

export interface Produto {
  // ...
  /** Título longo para a Shopee (até 120) — ausente = não preenchido (EDI-158). */
  tituloShopee?: string;
}
```

**Files this touches in the frontend** (all established paths, each with an existing test file):

| File | Change |
|---|---|
| `lib/models/produto.ts` | The optional field and the limit constant |
| `lib/produtos/produtoFormulario.ts` | `tituloShopee: produto.tituloShopee ?? ""` in the produto → form mapping, mirroring the `metaTitulo` line already there |
| `lib/produtos/validation.ts` | A length check mirroring the `LIMITE_TITULO_META` check at line 223 |
| `app/api/produtos/route.ts` and `app/api/produtos/[id]/route.ts` | Carry the field through on create and update, mirroring the `metaCatalogo` line |
| `components/admin/ProdutoForm.tsx` | The field with its live `n/120` counter, mirroring the `nome` counter at line 863 |

**Empty-string discipline (what keeps FR-034 true)**: the form holds `""` for an unfilled field, but
the save path converts `""` to "absent" — the same `.trim() || undefined` treatment the route already
applies to `linkModelo3d` and `caminhoArquivo3mf`. Without this, saving any product would write
`tituloShopee: ""` into every record it touches, which is a silent backfill by another name.

**Alternatives considered**:

- *Panel-only with a copy control* — the original decision, overturned by the product owner. It made
  the generated long title disposable.
- *Write the long title into `metaCatalogo.titulo`* — rejected, that field is the Facebook/Instagram
  social title with a 200-character limit and its own resolver; reusing it would corrupt an unrelated
  feature and give the Shopee title the wrong limit.
- *A migration adding `tituloShopee: ""` to every product* — rejected and explicitly forbidden by
  FR-034. It would rewrite every document to express something the absence of the key already says.
- *Publishing the long title to Shopee as part of this item* — rejected, out of scope; this item
  gives the title a home, nothing more.

---

## R-003: Reading a Server-Sent Events stream in the browser

**Decision**: Read the response with `fetch` + `ReadableStream` and parse the SSE frames in a small
own function, rather than using `EventSource`.

**Rationale**: `EventSource` can only issue GET requests and cannot send a multipart body, so it
cannot carry the photos. `fetch` with a streamed response body is the only option that sends
multipart and reads events, and it also gives the pre-stream HTTP status that R-005 and the
clarified failure model depend on. The parser is ~40 lines and is one of the units AC6 requires a
test for.

**Alternatives considered**:

- `EventSource` — rejected, cannot POST a body.
- A third-party SSE client library — rejected under Principle IV; the frame format is three field
  names and a blank-line terminator, and a dependency would still need its own wrapper for the
  multipart POST.

---

## R-004: Converting HEIC/HEIF in the browser

**Decision**: Use `heic-to` as a frontend dependency for the HEIC/HEIF → JPEG step, behind a thin
own wrapper so the panel does not call it directly.

**Rationale**: Browsers cannot decode HEIC natively — `canvas`/`createImageBitmap` fail on it, so the
conversion cannot be done with platform APIs alone. `heic-to` is the maintained successor to
`heic2any`, is tree-shakeable and ships its decoder as WebAssembly loaded on demand, so sellers who
never upload a HEIC do not pay for it. The wrapper keeps the dependency replaceable and gives the
AC6 conversion test a seam to drive.

**Resize**, by contrast, needs no dependency: `createImageBitmap` plus an `OffscreenCanvas` (or a
detached `<canvas>`) handles the longest-side-1568 px reduction and the re-encode, and lets the
encoder quality be stepped down until the result is under 5 MB.

**Alternatives considered**:

- `heic2any` — rejected, effectively unmaintained and ships a much larger always-loaded bundle.
- Converting HEIC on the server — rejected, the spec requires that only JPEG/PNG/WebP ever leave the
  browser (FR-027), so conversion must happen before the request.

**New dependency justification (Principle IV)**: one runtime dependency (`heic-to`), unavoidable
because the platform cannot decode the format, scoped to one wrapper module, lazily loaded.

---

## R-005: How the panel chooses the fake

**Decision**: Three public environment variables read at the client boundary:
`NEXT_PUBLIC_CATALOG_AI_URL` (the address the panel calls), `NEXT_PUBLIC_CATALOG_AI_MOCK`
(`"1"` selects the fake) and `NEXT_PUBLIC_AI_PANEL_DISABLED` (`true`, `1`, `yes` or `sim` hides the
button and the panel altogether; empty or absent shows them). A single
`criarClienteConteudoProduto()` factory returns either the real client or the fake, and
`painelDesativado()` answers the third; the panel receives the client and never reads the variables
itself.

The third variable was added on 2026-12-28, after the panel was built: the branch ships to production
before the AI service exists, and a button that promises generated content but returns scripted text
cannot be visible to a real seller. It errs towards hiding — several truthy spellings switch it on —
because showing the panel by mistake is the failure that reaches production, while hiding it by
mistake is fixed by clearing the variable.

**Rationale**: FR-010 requires switching to be configuration only, with no change to the panel. The
factory is the one place that knows which is which, so the panel is identical in both modes and the
panel's tests can inject the fake directly. `NEXT_PUBLIC_` is required because the panel runs in the
browser; the frontend already uses that prefix for browser-side configuration
(`NEXT_PUBLIC_MERCADOPAGO_PUBLIC_KEY`).

**Alternatives considered**: a Next.js route handler proxying to the service — rejected for this
item, it adds a server hop the contract does not describe and would make "no back end running" false.

---

## R-006: What form the fake takes

**Decision**: The fake is a plain module implementing the same client interface as the real one,
returning a scripted async iterable of results with small delays so the streaming is visible. It is
selected by the factory in R-005. It is **not** a network interceptor.

**Rationale**: The clarification fixed "in the frontend only"; among frontend options, implementing
the client interface is simpler than intercepting requests — no new dependency (MSW would be one), it
works in the browser and in tests unchanged, and the delays make the streaming demonstrable by hand.
Its scripted scenarios cover the success path and all three failures on both delivery paths.

**Alternatives considered**:

- MSW (Mock Service Worker) — rejected under Principle IV; it adds a dependency and a service-worker
  setup to reproduce a stream the fake can emit directly.
- A Next.js route handler serving fake SSE — rejected, same objection as R-005.

**Consequence to accept**: because the fake sits at the client interface rather than at the network,
it does not exercise the real SSE parser. This is covered by giving the parser its own unit tests fed
from the contract's example stream text (AC6 names stream parsing as a unit to test), so the parser
is tested against the contract even though the fake bypasses it.

---

## R-007: Satisfying Principle II for a UI feature in another repository

**Decision**: Three test layers, split by where the code lives:

| Layer | Where | Covers |
|---|---|---|
| Python unit (`pytest`) | this repo, `tests/unit/` | The shared result shapes and their rules, driven by the contract's own example stream parsed out of `contracts/product-content.md` |
| TypeScript unit (`vitest`) | frontend | HEIC conversion, resize, photo-count rule, title limits, SSE parsing, apply-to-form mapping |
| End-to-end (Playwright) | frontend | Stories 2–5 main flows against the fake, at 375 px and at desktop width |

**Rationale**: Principle II requires an end-to-end test of each user story's main flow, "Playwright
when a UI is part of the story". Stories 2–5 are UI, so Playwright is required by the constitution.
The frontend currently has `vitest` with `environment: "node"` and no browser testing at all, so this
feature installs Playwright there and adds a `jsdom` environment for the component-level units.

Story 1 (the contract) is not a UI story and has no HTTP endpoint to exercise, so its "end to end"
is the Python test that parses the contract document's example stream against the shared shapes —
this is what makes the contract executable rather than prose, and it is why SC-008 exists.

**The database the end-to-end layer writes to** (decided 2026-12-28, during implementation): its own,
started by `e2e/global-setup.ts` with `mongodb-memory-server` and stopped at the end. Two cases save a
real product and all of them sign in, and the only database the repository is configured against is
the live store's Atlas cluster. The setup seeds an admin whose e-mail and password are generated per
run — so no test credential exists in the repository — plus one category and the one product FR-034
needs, saved without the `tituloShopee` key.

Two mechanics follow from it. The web servers are declared on the projects rather than at the top of
`playwright.config.ts`, because a top-level `webServer` starts **before** `globalSetup` (see
`createGlobalSetupTasks` in the Playwright runner) and would inherit the Atlas URI from `.env.local`;
and `@next/env` only fills a variable that is not already in `process.env`, so the URI exported by
the setup is the one the server uses. The suite also runs as two invocations (`npm run e2e`), because
the fake is switched by a build-time `NEXT_PUBLIC_*` value and Next 16 refuses a second `next dev` in
the same directory.

**New dependency justification (Principle IV, frontend)**: `@playwright/test` (dev) — required by
Principle II for UI stories, no alternative satisfies it; `jsdom` + `@testing-library/react` (dev) —
needed because the existing vitest environment is `node` and cannot render a component.

**Alternatives considered**: component tests only, no Playwright — rejected, it would leave Stories
2–5 without the end-to-end test Principle II calls non-negotiable, and AC6 explicitly asks for the
panel to "run end to end against the local mock".

---

## R-008: Whether this repository gets Pydantic models at all

**Decision**: Yes — `src/catalog_ai/domain/product_content.py` holds the result and error shapes and
their rules (title limits, objection count range, dimension origin, photo count and format rules) as
Pydantic models, with no FastAPI import and no endpoint.

**Rationale**: The clarified answer was "tests follow the code", with a contract-example parsing test
here. That test needs something to parse *into*, and the models are also exactly what the real
endpoint will validate against when it is built, so this is not speculative work. Keeping them in
`domain` satisfies Principle I: no I/O, no framework, nothing pointing outward.

**Scope line**: models and their validation rules only. No router, no use case, no port, no adapter,
no prompt file — those belong to the item that builds the endpoint.

**Alternatives considered**: contract markdown with no Python at all — rejected by the clarification;
full request/response schemas and an endpoint skeleton — rejected as pulling the next item forward.

---

## Unknowns remaining

None. Every `NEEDS CLARIFICATION` from the Technical Context is resolved above or in the spec's
Clarifications section. R-002's open decision has since been answered by the product owner — the long
title gets a field — and that answer is recorded in R-002, in the spec's Clarifications and in the
spec's narrowed Out of Scope section.
