---

description: "Task list template for feature implementation"
---

# Tasks: [FEATURE NAME]

**Input**: Design documents from `/specs/[###-feature-name]/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Tests are MANDATORY (Constitution Principle II, NON-NEGOTIABLE). Every business rule gets unit tests, every boundary-crossing use case gets an integration test, and every user story gets at least one end-to-end test through the HTTP API with `httpx`. Plain Pydantic models and straight data mapping do NOT get tests of their own.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

Fixed by Constitution Principle I and the Technology Defaults:

- **Source**: `src/<package>/{domain,application,infrastructure,api}`
- **Prompts**: `prompts/` (versioned files, never strings in business logic)
- **Tests**: `tests/{unit,integration,e2e}`
- Adjust only the `<package>` and module names based on plan.md structure

<!-- 
  ============================================================================
  IMPORTANT: The tasks below are SAMPLE TASKS for illustration purposes only.
  
  The /speckit.tasks command MUST replace these with actual tasks based on:
  - User stories from spec.md (with their priorities P1, P2, P3...)
  - Feature requirements from plan.md
  - Entities from data-model.md
  - Endpoints from contracts/
  
  Tasks MUST be organized by user story so each story can be:
  - Implemented independently
  - Tested independently
  - Delivered as an MVP increment
  
  DO NOT keep these sample tasks in the generated tasks.md file.
  ============================================================================
-->

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [ ] T001 Create project structure per implementation plan (`src/<package>/{domain,application,infrastructure,api}`, `prompts/`, `tests/{unit,integration,e2e}`)
- [ ] T002 Initialize the project with `uv` and `pyproject.toml` (Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, pytest, httpx)
- [ ] T003 [P] Configure `ruff` (lint + format) and `mypy --strict` for `src/`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure that MUST be complete before ANY user story can be implemented

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

Examples of foundational tasks (adjust based on your project):

- [ ] T004 Define the ports (`typing.Protocol`) in `src/<package>/application/ports.py` for every external service this feature touches
- [ ] T005 [P] Implement the single LLM adapter in `src/<package>/infrastructure/` with typed input/output, Pydantic parsing of model output, and retry-once-then-clear-error handling
- [ ] T006 [P] Setup FastAPI routing and the single wiring point (dependencies or container module) in `src/<package>/api/`
- [ ] T007 Create base domain entities that all stories depend on in `src/<package>/domain/`
- [ ] T008 Configure error handling and `logging` for agent runs (input, tool calls, output, errors — no secrets or personal data)
- [ ] T009 Setup configuration via `pydantic-settings` reading environment variables
- [ ] T010 [P] Add test fakes / recorded model responses so unit and integration tests never call a live model

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - [Title] (Priority: P1) 🎯 MVP

**Goal**: [Brief description of what this story delivers]

**Independent Test**: [How to verify this story works on its own]

### Tests for User Story 1 (MANDATORY) ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [ ] T011 [P] [US1] Unit tests for [business rule] (expected path + edge and failure cases) in tests/unit/test_[name].py
- [ ] T012 [P] [US1] Integration test for [use case crossing a boundary] in tests/integration/test_[name].py
- [ ] T013 [P] [US1] End-to-end test of the main flow through the HTTP API with httpx in tests/e2e/test_[name].py

### Implementation for User Story 1

- [ ] T014 [P] [US1] Create [Entity1] in src/<package>/domain/[entity1].py
- [ ] T015 [P] [US1] Create [Entity2] in src/<package>/domain/[entity2].py
- [ ] T016 [US1] Implement [UseCase] in src/<package>/application/[use_case].py against its port (depends on T014, T015)
- [ ] T017 [P] [US1] Add the versioned prompt file for [agent] in prompts/[name].md
- [ ] T018 [US1] Implement the [adapter] in src/<package>/infrastructure/[adapter].py
- [ ] T019 [US1] Implement [endpoint] router and request/response schemas in src/<package>/api/[file].py
- [ ] T020 [US1] Add validation and error handling (invalid model output: retry once, then a clear error)
- [ ] T021 [US1] Add agent-run logging for user story 1 (no secrets or personal data)

**Checkpoint**: At this point, User Story 1 should be fully functional and testable independently

---

## Phase 4: User Story 2 - [Title] (Priority: P2)

**Goal**: [Brief description of what this story delivers]

**Independent Test**: [How to verify this story works on its own]

### Tests for User Story 2 (MANDATORY) ⚠️

- [ ] T022 [P] [US2] Unit tests for [business rule] in tests/unit/test_[name].py
- [ ] T023 [P] [US2] Integration test for [use case crossing a boundary] in tests/integration/test_[name].py
- [ ] T024 [P] [US2] End-to-end test of the main flow with httpx in tests/e2e/test_[name].py

### Implementation for User Story 2

- [ ] T025 [P] [US2] Create [Entity] in src/<package>/domain/[entity].py
- [ ] T026 [US2] Implement [UseCase] in src/<package>/application/[use_case].py
- [ ] T027 [US2] Implement [endpoint] in src/<package>/api/[file].py
- [ ] T028 [US2] Integrate with User Story 1 components (if needed)

**Checkpoint**: At this point, User Stories 1 AND 2 should both work independently

---

## Phase 5: User Story 3 - [Title] (Priority: P3)

**Goal**: [Brief description of what this story delivers]

**Independent Test**: [How to verify this story works on its own]

### Tests for User Story 3 (MANDATORY) ⚠️

- [ ] T029 [P] [US3] Unit tests for [business rule] in tests/unit/test_[name].py
- [ ] T030 [P] [US3] Integration test for [use case crossing a boundary] in tests/integration/test_[name].py
- [ ] T031 [P] [US3] End-to-end test of the main flow with httpx in tests/e2e/test_[name].py

### Implementation for User Story 3

- [ ] T032 [P] [US3] Create [Entity] in src/<package>/domain/[entity].py
- [ ] T033 [US3] Implement [UseCase] in src/<package>/application/[use_case].py
- [ ] T034 [US3] Implement [endpoint] in src/<package>/api/[file].py

**Checkpoint**: All user stories should now be independently functional

---

[Add more user story phases as needed, following the same pattern]

---

## Phase N: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that affect multiple user stories

- [ ] TXXX [P] Documentation updates in docs/
- [ ] TXXX Code cleanup and refactoring
- [ ] TXXX Performance optimization across all stories
- [ ] TXXX [P] Fill remaining unit-test gaps for business rules in tests/unit/
- [ ] TXXX Security check: no secrets in code, logs or test fixtures
- [ ] TXXX Quality gates: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`, `uv run pytest` all pass
- [ ] TXXX Deliver the manual test flow (Principle V): prerequisites, test data, numbered steps, expected result per step, and the commands that run the automated tests
- [ ] TXXX Run quickstart.md validation

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on Setup completion - BLOCKS all user stories
- **User Stories (Phase 3+)**: All depend on Foundational phase completion
  - User stories can then proceed in parallel (if staffed)
  - Or sequentially in priority order (P1 → P2 → P3)
- **Polish (Final Phase)**: Depends on all desired user stories being complete

### User Story Dependencies

- **User Story 1 (P1)**: Can start after Foundational (Phase 2) - No dependencies on other stories
- **User Story 2 (P2)**: Can start after Foundational (Phase 2) - May integrate with US1 but should be independently testable
- **User Story 3 (P3)**: Can start after Foundational (Phase 2) - May integrate with US1/US2 but should be independently testable

### Within Each User Story

- Tests MUST be written and FAIL before implementation (Principle II)
- Domain entities before application use cases
- Use cases and ports before infrastructure adapters
- Adapters before API routers
- Core implementation before integration
- A story is complete only when its quality gates pass; then move to the next priority

### Parallel Opportunities

- All Setup tasks marked [P] can run in parallel
- All Foundational tasks marked [P] can run in parallel (within Phase 2)
- Once Foundational phase completes, all user stories can start in parallel (if team capacity allows)
- All tests for a user story marked [P] can run in parallel
- Models within a story marked [P] can run in parallel
- Different user stories can be worked on in parallel by different team members

---

## Parallel Example: User Story 1

```bash
# Launch all tests for User Story 1 together:
Task: "Unit tests for [business rule] in tests/unit/test_[name].py"
Task: "Integration test for [use case] in tests/integration/test_[name].py"
Task: "End-to-end test of the main flow in tests/e2e/test_[name].py"

# Launch all domain entities for User Story 1 together:
Task: "Create [Entity1] in src/<package>/domain/[entity1].py"
Task: "Create [Entity2] in src/<package>/domain/[entity2].py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL - blocks all stories)
3. Complete Phase 3: User Story 1
4. **STOP and VALIDATE**: Test User Story 1 independently, then deliver the manual test flow for the human to run (Principle V)
5. Deploy/demo if ready

### Incremental Delivery

1. Complete Setup + Foundational → Foundation ready
2. Add User Story 1 → Test independently → Deploy/Demo (MVP!)
3. Add User Story 2 → Test independently → Deploy/Demo
4. Add User Story 3 → Test independently → Deploy/Demo
5. Each story adds value without breaking previous stories

### Parallel Team Strategy

With multiple developers:

1. Team completes Setup + Foundational together
2. Once Foundational is done:
   - Developer A: User Story 1
   - Developer B: User Story 2
   - Developer C: User Story 3
3. Stories complete and integrate independently

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Each user story should be independently completable and testable
- Verify tests fail before implementing; never skip, disable or weaken a test to make it pass
- Commit after each task or logical group
- Stop at any checkpoint to validate story independently
- Avoid: vague tasks, same file conflicts, cross-story dependencies that break independence
