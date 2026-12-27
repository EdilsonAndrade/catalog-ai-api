# CLAUDE.md

## Project

This repo follows Spec Kit. The rules of the project are in `.specify/memory/constitution.md` and always come first.

## Git

- Always create a new branch from an up-to-date `main` before changing code. Never commit to `main`.
- Branch names: `feat/<issue-id>-short-title` or `fix/<issue-id>-short-title`.
- Small commits with clear messages. Do not push or open a PR unless I ask.

## Questions

- When something is unclear, ambiguous or missing, stop and ask me before deciding. Do not guess.
- Use the AskUserQuestion tool when it is available, one question at a time, with 2 to 4 short options and your recommended option first.
- Explain in one sentence why the answer matters.
- After my answer, record the decision in the spec or plan, then continue.

## Commands

- `/new-item <idea>`: turns a plain-language idea into a Linear issue draft, waits for my ok, then creates it in Linear with status "Todo".
- `/work-item <ID>`: reads the Linear issue, moves it to "In Progress", creates the branch and runs `/speckit.specify`, `/speckit.clarify`, `/speckit.plan` and `/speckit.tasks`, then stops for my review before `/speckit.implement`.

## Git

- Always create a new branch from an up-to-date `main` before changing code. Never commit to `main`.
- Branch names: `feat/<issue-id>-short-title` or `fix/<issue-id>-short-title`.
- When a step is done, show me the diff summary and suggest a commit message in Conventional Commits format (for example `feat(ABC-123): add product copy agent`).
- Do not commit until I approve the message. After my ok, commit with that message.
- Do not push or open a PR unless I ask.

## Repositories

- Backend (this repo): Python FastAPI AI service.
- Frontend: Next.js app at `../voxelasduo-app`. It owns the database and calls this service only for the AI features.
- Start Claude Code in this repo with `claude --add-dir ../<nextjs-folder>` so both projects are visible.
- The spec, plan and tasks live in this repo, even when a feature also changes the frontend.

## Linear status flow

- Todo: created by /new-item.
- In Progress: when /work-item starts.
- In Review: after /speckit.implement, with all quality gates green, waiting for my review.