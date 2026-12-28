# CLAUDE.md

## Project

This repo follows Spec Kit. The rules of the project are in `.specify/memory/constitution.md` and always come first.

## Git

- Always create a new branch from an up-to-date `main` before changing code. Never commit to `main`.
- Branch names: `feat/<issue-id>-short-title` or `fix/<issue-id>-short-title` (`chore/<short-title>` for /fast-item).
- Small commits with clear messages.
- When a step is done, show me the diff summary and suggest a commit message in Conventional Commits format (for example `feat(ABC-123): add product copy agent`).
- Do not commit until I approve the message. After my ok, commit with that message.
- Do not push or open a PR unless I ask.

## Questions

- When something is unclear, ambiguous or missing, stop and ask me before deciding. Do not guess.
- Use the AskUserQuestion tool when it is available, one question at a time, with 2 to 4 short options and your recommended option first.
- Explain in one sentence why the answer matters.
- After my answer, record the decision in the spec or plan, then continue.

## Commands

- `/new-item <idea>`: turns a plain-language idea into a Linear issue draft, waits for my ok, then creates it in Linear with status "Todo".
- `/work-item <ID>`: reads the Linear issue, moves it to "In Progress", creates the branch and runs `/speckit.specify`, `/speckit.clarify`, `/speckit.plan` and `/speckit.tasks`, then stops for my review before `/speckit.implement`.
- `/fast-item <change>`: small, low-risk change straight to code, with no Linear issue and no Spec Kit.
- `/commit-item`: runs the gates, shows the diff and a suggested commit message, and commits only after my ok.
- `/push-item`: shows branch, commits and a PR draft; after my ok, pushes, opens the PR and comments on Linear.

## Finishing an implementation

When an implementation is done (after `/speckit.implement` or `/fast-item`), end your report with a section called "How to test it manually" whenever there is something a person can check:

- Numbered steps I can follow in order, starting from a clean state: the commands to start each service, the URL to open, what to click or type, and the files or inputs to use.
- After each step, what I should see if it works.
- Include at least one error case (for example a wrong input) and what it should show.
- Cover both mobile and desktop when the change has a UI.
- If the steps already exist in the feature's `quickstart.md`, show them here anyway, so I don't have to open the file.
- If nothing can be tested by hand, say so in one line.

## Repositories

- Backend (this repo): Python FastAPI AI service.
- Frontend: Next.js app at `../voxelasduo-app`. It owns the database and calls this service only for the AI features.
- Start Claude Code in this repo with `claude --add-dir ../<nextjs-folder>` so both projects are visible.
- The spec, plan and tasks live in this repo, even when a feature also changes the frontend.

## Linear status flow

- Todo: created by /new-item.
- In Progress: when /work-item starts.
- In Review: after /speckit.implement, with all quality gates green, waiting for my review.