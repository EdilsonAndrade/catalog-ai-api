# Implementation Plan: [FEATURE]

**Branch**: `[###-feature-name]` | **Date**: [DATE] | **Spec**: [link]
**Input**: Feature specification from `/specs/[###-feature-name]/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/plan-template.md` for the execution workflow.

## Summary

[Extract from feature spec: primary requirement + technical approach from research]

## Technical Context

<!--
  ACTION REQUIRED: Replace the content in this section with the technical details
  for the project. The structure here is presented in advisory capacity to guide
  the iteration process.
-->

**Language/Version**: [e.g., Python 3.11, Swift 5.9, Rust 1.75 or NEEDS CLARIFICATION]  
**Primary Dependencies**: [e.g., FastAPI, UIKit, LLVM or NEEDS CLARIFICATION]  
**Storage**: [if applicable, e.g., PostgreSQL, CoreData, files or N/A]  
**Testing**: [e.g., pytest, XCTest, cargo test or NEEDS CLARIFICATION]  
**Target Platform**: [e.g., Linux server, iOS 15+, WASM or NEEDS CLARIFICATION]
**Project Type**: [e.g., library/cli/web-service/mobile-app/compiler/desktop-app or NEEDS CLARIFICATION]  
**Performance Goals**: [domain-specific, e.g., 1000 req/s, 10k lines/sec, 60 fps or NEEDS CLARIFICATION]  
**Constraints**: [domain-specific, e.g., <200ms p95, <100MB memory, offline-capable or NEEDS CLARIFICATION]  
**Scale/Scope**: [domain-specific, e.g., 10k users, 1M LOC, 50 screens or NEEDS CLARIFICATION]

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Answer every gate explicitly. Any "no" MUST be justified in Complexity Tracking below.

| # | Principle | Gate | Status |
|---|-----------|------|--------|
| I | Clean Architecture, Modular Python | Does the design place each piece in `domain` / `application` / `infrastructure` / `api`, with dependencies pointing inward and every external service behind a `typing.Protocol` port? | [PASS/FAIL] |
| II | Tests per Business Rule (NON-NEGOTIABLE) | Does every business rule get unit tests, every boundary-crossing use case an integration test, and every user story an end-to-end test through the HTTP API? | [PASS/FAIL] |
| III | Reliable AI Agents | Do all LLM calls go through the single typed adapter, with versioned prompt files, Pydantic-validated output (retry once, then a clear error), no live model in tests, dry-run by default for external side effects, and logging of input/tool calls/output/errors without secrets? | [PASS/FAIL] |
| IV | Simplicity and Type Safety | Is this the simplest design that meets the spec, with every new dependency justified and declared in `pyproject.toml`, full type hints, and config/secrets via `pydantic-settings`? | [PASS/FAIL] |
| V | Human Validation Flow | Does the plan end with a manual test flow (prerequisites, test data, numbered steps, expected results, test commands) for the human to run? | [PASS/FAIL] |

**Technology Defaults**: confirm Python 3.12+, `uv`, FastAPI, Pydantic v2, pytest, `httpx`,
`ruff`, `mypy --strict`. Record any deviation here with its reason.

## Project Structure

### Documentation (this feature)

```text
specs/[###-feature]/
├── plan.md              # This file (/speckit.plan command output)
├── research.md          # Phase 0 output (/speckit.plan command)
├── data-model.md        # Phase 1 output (/speckit.plan command)
├── quickstart.md        # Phase 1 output (/speckit.plan command)
├── contracts/           # Phase 1 output (/speckit.plan command)
└── tasks.md             # Phase 2 output (/speckit.tasks command - NOT created by /speckit.plan)
```

### Source Code (repository root)
<!--
  ACTION REQUIRED: Replace the package name and the module names below with the
  concrete files for this feature. The four layers and the three test
  directories are fixed by Principle I and the Technology Defaults; do not
  reshape them. Any other layout MUST be justified in Complexity Tracking.
-->

```text
src/<package>/
├── domain/            # entities and business rules (no FastAPI, no SDKs, no I/O)
├── application/       # use cases + ports as typing.Protocol
├── infrastructure/    # adapters: LLM provider, store API, storage
└── api/               # FastAPI routers and request/response schemas

prompts/               # versioned prompt files (Principle III)

tests/
├── unit/              # business rules
├── integration/       # use cases crossing a boundary
└── e2e/               # one per user story, through the HTTP API with httpx
```

**Structure Decision**: [Document the selected structure and reference the real
directories captured above]

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| [e.g., 4th project] | [current need] | [why 3 projects insufficient] |
| [e.g., Repository pattern] | [specific problem] | [why direct DB access insufficient] |
