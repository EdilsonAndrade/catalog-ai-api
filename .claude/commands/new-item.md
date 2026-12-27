---
description: Read a Linear work item and take it through Spec Kit up to the task list
argument-hint: <Linear issue ID, e.g. ABC-123>
---

Work item: $ARGUMENTS

1. Use the Linear MCP tools to fetch the issue $ARGUMENTS: title, description, acceptance criteria, labels and comments.
2. If the issue is not found or Linear is not connected, stop and tell me. Do not invent the content.
3. Move the issue to "In Progress" in Linear.
4. Summarize the issue in a few lines and list anything unclear or missing (scope, inputs, expected output, acceptance criteria).
5. Run `git checkout main && git pull`, then create a branch named after the issue, for example `feat/ABC-123-short-title`.
6. Run /speckit.specify with the issue title, the description and the acceptance criteria as the feature description. Keep technology choices out of it.
7. Run /speckit.clarify. Ask me every open question following the "Questions" rule in CLAUDE.md, and wait for my answers.
8. Run /speckit.plan. The plan MUST pass the Constitution Check. If the feature touches both backend and frontend, define the API contract first, as Principle VI requires.
9. Run /speckit.tasks. Every feature task lists the tests that go with it, split into backend and frontend tasks when both are involved.
10. STOP. Add a comment on the Linear issue with the paths of the spec, plan and tasks. Show me the same paths, a short summary of each and the suggested commit message for these files.
11. Do not run /speckit.implement until I review the plan, the contract and the tasks and say "go".