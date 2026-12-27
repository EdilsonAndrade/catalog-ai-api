# Feature Specification: Running Service Skeleton for the AI Service

**Feature Branch**: `feat/EDI-157-fastapi-skeleton`
**Created**: 2026-12-27
**Status**: Draft
**Source**: Linear [EDI-157](https://linear.app/edilsonandrade/issue/EDI-157/backend-boilerplate-running-fastapi-skeleton-for-the-ai-service) — "Backend boilerplate: running FastAPI skeleton for the AI service"

**Input**: This repository is the AI service for the store. The storefront application owns the database and calls this service only for AI features. Today the repository holds nothing but a README and there is no runnable application. This feature delivers a clean, running skeleton that the first real AI feature can build on: no product behaviour and no AI feature, only the structure, the wiring and the quality gates, all green.

## Clarifications

### Session 2026-12-27

- Q: Is a shared-secret caller check part of this skeleton, and is the status endpoint publicly reachable? → A: Caller authentication is a later issue; the status endpoint is publicly reachable in this skeleton.
- Q: What should the model-provider port expose at this stage? → A: One operation only — send a prompt, get text back.
- Q: What happens when the approved cross-origin list is unset or empty? → A: The service starts normally and permits no cross-origin request until origins are configured.
- Q: Should the provider's client library be a declared dependency in this issue? → A: Yes — install it now and have the adapter genuinely call it; tests still use the stand-in.
- Q: What shape should the status response take? → A: Three flat fields — status, version, and a boolean saying whether the provider credential is configured.
- Q: Should the layering rule get an automated guard, at the cost of a second test at one level? → A: Yes. Acceptance criterion 7 is amended from "exactly one test per level" to **"at least one test per level"**, and an automated import guard is added for the layering rule (FR-008a).
- Q: Given that amendment, should the cross-origin story get its own end-to-end test rather than riding inside the status endpoint's? → A: Yes — US3 gets its own end-to-end test, restoring its independence and satisfying Principle II literally.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Confirm the service is running and correctly configured (Priority: P1)

A developer, or an automated uptime check, needs to know in one request whether the service is alive, which build is answering, and whether it has been given the credential it needs to reach the model provider — without spending money or waiting on the provider to find out.

**Why this priority**: Nothing else in the skeleton can be demonstrated until the service starts and answers a request. This is the smallest slice that proves the application runs at all, and it is the slice every later feature and every deployment check depends on.

**Independent Test**: Start the service from a fresh checkout and request the status endpoint. The response alone confirms the process is up, identifies the build, and reports configuration readiness. Delivers value with nothing else implemented.

**Acceptance Scenarios**:

1. **Given** the service is running with a model-provider credential configured, **When** a client requests the status endpoint, **Then** the response succeeds and reports that the service is up, which release is answering, and that the credential is present.
2. **Given** the service is running with no model-provider credential configured, **When** a client requests the status endpoint, **Then** the response still succeeds and reports that the service is up and that the credential is absent.
3. **Given** a client requests the status endpoint, **When** the response is produced, **Then** no request is made to the model provider at any point while answering.
4. **Given** the release identifier recorded in the project's own packaging metadata changes, **When** a client requests the status endpoint, **Then** the reported release matches the new value with no other change to the service.

---

### User Story 2 - Exercise the service without reaching a model provider (Priority: P2)

A developer writing or running tests needs every automated test to pass offline, at no cost and with repeatable results, by substituting a stand-in for the model provider instead of calling it.

**Why this priority**: Depends on the service existing (P1), and is what makes every later AI feature affordable and deterministic to develop. Without it, the first real feature has no honest way to be tested.

**Independent Test**: Run the automated test suite with no network access and no provider credential. All tests pass and no provider call is attempted.

**Acceptance Scenarios**:

1. **Given** the automated test suite, **When** it runs with no network access and no provider credential, **Then** every test passes and nothing attempts to reach a model provider.
2. **Given** a test that needs model behaviour, **When** it substitutes a stand-in for the model provider, **Then** the substitution requires no change to the business-rule or use-case code under test.
3. **Given** the business-rule and use-case code, **When** an automated check inspects what it depends on, **Then** it depends on no web framework, no provider client library, and no input/output library — and the check fails the suite if that ever stops being true.
4. **Given** the suite runs, **When** its results are reported, **Then** it demonstrates all three levels of testing the project requires: at least one isolated-rule test, at least one boundary-crossing test, and at least one test driving the service through its own interface.

---

### User Story 3 - Let the storefront reach the service during local development (Priority: P3)

A developer running the storefront application locally needs it to be able to call this service from the browser, while origins that were not approved are refused — and needs to change the approved list per environment without editing or redeploying code.

**Why this priority**: Depends on the service existing (P1). It is what makes the two repositories usable together on one machine, but the service is already demonstrable and testable without it.

**Independent Test**: Request the status endpoint presenting an approved development origin and then an unapproved one; compare which is permitted.

**Acceptance Scenarios**:

1. **Given** the storefront's local development origin is on the approved list, **When** the browser makes a cross-origin request to the service, **Then** the request is permitted.
2. **Given** an origin that is not on the approved list, **When** it makes a cross-origin request to the service, **Then** it is not permitted.
3. **Given** a different set of approved origins is supplied through the environment, **When** the service is restarted, **Then** the new list takes effect with no change to any source file.

---

### User Story 4 - Install, run and verify from the README alone (Priority: P4)

Someone cloning the repository for the first time — a new contributor, or the same developer on another machine — needs to get the service installed, running and verified by following the README and nothing else.

**Why this priority**: Depends on everything above being real; it is the slice that makes the work transferable. Valuable, but the service functions whether or not the README is accurate.

**Independent Test**: On a clean checkout, follow the README's steps verbatim and confirm each stated command works and the service answers.

**Acceptance Scenarios**:

1. **Given** a fresh clone and the README, **When** a reader follows its install, run and test steps in order, **Then** each step works as written and the service answers its status endpoint.
2. **Given** the README, **When** it is read, **Then** it contains no instruction belonging to a different language's toolchain.
3. **Given** the running service, **When** a developer opens its interactive API documentation page, **Then** the status endpoint is listed there.
4. **Given** the repository's quality gates, **When** they are run as the README describes, **Then** style checks, formatting checks, type checks and tests all pass.

---

### Edge Cases

- **Credential absent**: the service MUST still start and answer its status endpoint, reporting the credential as absent rather than failing to boot. A skeleton that cannot start without a paid credential cannot be tested or onboarded.
- **Credential present but invalid**: out of scope for the status endpoint, which reports presence of configuration only and never validates a credential against the provider.
- **Approved-origin list empty or unset**: the service starts and permits no cross-origin request (FR-014). Never "permit everything", which is the common and dangerous default.
- **Model identifier unset**: the service MUST fall back to the agreed default rather than failing or leaving the choice unspecified.
- **Secrets in output**: no credential value may appear in source, logs, test fixtures, the status response, or the committed example configuration — only placeholders.
- **Inward dependency violated**: a boundary breach MUST fail the test suite, via the automated guard of FR-008a. Never left to reviewer memory.
- **Prompt store empty**: the repository MUST carry a tracked home for versioned prompts even while no prompt exists, so the first feature does not have to invent one.

## Requirements *(mandatory)*

### Functional Requirements

**Service status**

- **FR-001**: The service MUST expose a status endpoint that succeeds and reports whether the process is up.
- **FR-002**: The status response MUST identify the release that is answering, taken from the project's own packaging metadata — not from an environment variable and not from a value written into the code by hand.
- **FR-003**: The status response MUST report whether the model-provider credential is configured, as a plain present/absent fact.
- **FR-003a**: The status response MUST be three flat fields and nothing more: the process status, the release, and a boolean for whether the provider credential is configured. No nesting, no array of checks, no additional field — a consumer asserts on three top-level keys.
- **FR-004**: The service MUST NOT contact the model provider while answering a status request, under any configuration.
- **FR-005**: The status response MUST NOT disclose the credential's value, nor any other secret.
- **FR-006**: The status endpoint MUST appear in the service's interactive API documentation.

**Structure and boundaries**

- **FR-007**: The source MUST be organised into four named layers — business rules, use cases and ports, external-system adapters, and the HTTP interface — under the agreed package layout, alongside a test tree separated into the three required test levels.
- **FR-008**: Dependencies between layers MUST point inward only. The business-rule and use-case layers MUST NOT depend on a web framework, a provider client library, or an input/output library.
- **FR-008a**: FR-008 MUST be enforced by an automated check that fails the test suite when a forbidden import appears in the business-rule or use-case layer, including an import, absolute or relative, from one of this service's own outer layers. The check MUST read the layers' own source rather than relying on what a test run happens to import, so a violation is caught whether or not any test exercises the offending module. Reviewer attention is not an acceptable substitute: a rule this feature exists to establish must be defended automatically from the first commit.
- **FR-009**: Access to the model provider MUST be declared as a port in the use-case layer, with its adapter in the external-system layer.
- **FR-009a**: The provider's client library MUST be a declared dependency of this feature, and the adapter MUST genuinely call it rather than standing in as a placeholder that raises. The adapter stays unexercised by the automated suite, which uses the stand-in instead (FR-022), so the real path is wireable and reviewable without any test spending money.
- **FR-010**: A test MUST be able to substitute a stand-in implementation of that port without modifying business-rule or use-case code.
- **FR-011**: The composition of the application — which adapter satisfies which port — MUST happen in one identifiable place.
- **FR-012**: The repository MUST contain a tracked, initially empty home for versioned prompt files.

**Configuration**

- **FR-013**: The model-provider credential, the model identifier, and the approved cross-origin list MUST all be read from the environment. The model identifier MUST fall back to the agreed default when unset.
- **FR-014**: When the approved cross-origin list is unset or empty, the service MUST still start and MUST permit no cross-origin request at all. It MUST NOT fall back to permitting every origin, and MUST NOT fall back to a hardcoded origin. A developer opts in by configuring the list.
- **FR-015**: A committed example configuration file MUST list every variable the service reads, with placeholder values only. The real configuration file MUST be excluded from version control.
- **FR-016**: No secret value may be committed to the repository or written to logs, fixtures or responses.

**Cross-origin access**

- **FR-017**: Cross-origin requests from an approved origin MUST be permitted; requests from an origin not on the list MUST NOT be.
- **FR-018**: Changing the approved list MUST require only an environment change and a restart, never a source change.

**Model-provider port surface**

- **FR-019**: The port MUST expose exactly one operation — given a prompt, return text — and no more, so the skeleton stays a skeleton. The operation MUST be typed at both ends. Structured-output parsing is deliberately deferred to the first feature that needs a structured shape; this feature MUST NOT invent one.

**Caller authentication**

- **FR-020**: This skeleton MUST NOT authenticate its caller. The status endpoint is publicly reachable, as uptime probes expect. The shared-secret check the README describes belongs to a later issue, and arrives with the first endpoint that carries data. Consequently the status response MUST remain safe to expose publicly: it reports that a credential is configured, never any part of its value (see FR-005).

**Quality gates**

- **FR-021**: The automated test suite MUST contain **at least one** test at each of the three required levels — an isolated-rule test, a boundary-crossing test, and a test driving the service through its own interface — and all MUST pass. More than one at a level is permitted where a rule genuinely needs its own guard (FR-008a), but the suite MUST NOT be padded: every test present MUST defend a stated requirement.
- **FR-022**: No automated test may contact a live model provider.
- **FR-023**: Style checks, formatting checks and strict type checks MUST all pass over the source.
- **FR-024**: The README MUST describe installing, running and testing this service with its actual toolchain, and MUST NOT carry instructions from another language's toolchain.

### Key Entities

- **Service status**: what the status endpoint reports, as three flat fields — liveness, the answering release, and whether the provider credential is configured. Carries no secret and no provider-derived data.
- **Settings**: the service's resolved configuration, assembled from the environment — provider credential, model identifier, approved cross-origin list — with a default for the model identifier.
- **Model-provider port**: the declared, provider-agnostic way the use-case layer reaches a model. Satisfied by a real adapter when running and by a stand-in when testing.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A developer with a fresh clone and the README alone gets the service installed, running and answering its status endpoint, with no undocumented step and no help from anyone else.
- **SC-002**: The status endpoint answers successfully whether or not a provider credential is configured, and in both cases makes zero calls to the model provider.
- **SC-003**: The full automated test suite passes with no network access and no provider credential, covering all three required test levels.
- **SC-004**: Every quality gate the project requires — style, formatting, types and tests — passes on the delivered skeleton, with no gate skipped, disabled or weakened.
- **SC-005**: A request from the approved local development origin is permitted and a request from an unapproved origin is not, demonstrated without editing any source file.
- **SC-006**: Swapping the model provider for a stand-in requires changes only in test code, with no edit to business-rule or use-case code.
- **SC-007**: No secret value appears anywhere in the repository, its logs, its fixtures or its responses.
- **SC-008**: The first real AI feature can begin by adding to the existing layers, without first having to create a layer, a test level, a configuration mechanism or a prompt home.
- **SC-009**: Adding a forbidden import to the business-rule or use-case layer fails the test suite — demonstrable by adding one, watching the suite go red, and removing it again.

## Out of Scope

- Product photo analysis
- Copy generation
- Objection handling
- Streaming responses
- Any change to the storefront application
- Any product behaviour or AI feature beyond proving the wiring works

## Pre-settled Decisions

Decided before the issue was created. These are inputs to this specification, not choices to be revisited during planning.

- **Package name**: `catalog_ai`, deliberately brand-neutral; the layout is therefore `src/catalog_ai/{domain,application,infrastructure,api}`.
- **Release identifier source**: the release reported by the status endpoint comes from `pyproject.toml`, not an environment variable and not a hand-written constant.
- **Prompt home**: an empty `prompts/` directory is created and tracked now, so the versioned-prompts principle has a home from the first feature onward.
- **Default model identifier**: `claude-sonnet-5-6`, overridable by an environment variable.
- **Status payload**: reports process status *and* whether the provider credential is configured, determined from configuration presence only — never by calling the provider.

## Assumptions

- The project constitution governs the layer names, the three test levels, the toolchain and the quality gates; this specification does not restate or override them.
- The only consumer of this service is the storefront application, server-to-server, with the browser never calling this service directly in production. Cross-origin support is therefore a local-development convenience, which is why an unset origin list permits nothing rather than everything (FR-014).
- The status endpoint is the single endpoint in this feature; no other route is in scope.
- "At least one test per level" is a deliberate floor proving each level works, not a target to pad. A second test at a level is warranted only when it defends a requirement the first does not — which is why the import guard earned one and nothing else did.
- The repository has no existing application code, so nothing here is a migration and no backward compatibility is owed.
- The stand-in for the model provider lives in test code only and ships with the tests, not with the service.

## Dependencies

- A model-provider credential is needed to exercise the real adapter by hand, but not to start the service, answer its status endpoint, or run any automated test.
- The storefront application's local development origin must be known to populate the approved cross-origin list for local use.
