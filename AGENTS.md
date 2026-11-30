# AGENTS.md — rules for any coding agent in this repo

This file applies to Claude Code, plus any second model or subagent you bring in. CLAUDE.md holds the project context; this file holds the working rules.

## Roles
- **Ronnie (human owner):** approves phase gates, does the steps that need a human (Discord test TAO request, VPS purchase, running deploy scripts, recording the demo video), and has final say on the mechanism.
- **Builder agent (Claude Code):** implements tasks from `docs/ROADMAP.md` one task ID at a time.
- **Reviewer subagent (optional):** before closing each phase, start a fresh subagent with no build context. Ask it to attack the mechanism and the code for gaming vectors, using `docs/02_mechanism_spec.md` §6 as the checklist. Record what it finds in PROGRESS.md. Don't let the builder mark its own phase as done.

## Task loop
1. Pick the next `todo` task in ROADMAP.md, in order unless a dependency says otherwise.
2. Restate the task's acceptance criteria in one or two lines before writing code.
3. Implement it with tests.
4. Run `ruff check . && pytest -q` (and `mypy litmus` once it's set up).
5. Update `docs/PROGRESS.md`:
   - task status
   - what changed
   - any decision, recorded in the Decisions table with date and reason
   - any new open question
6. Commit with a message like `P1-T03: decoy evader variant`.

## Stop and ask Ronnie when
- a phase's acceptance checks pass (this is the phase gate)
- the mechanism needs to change
- a Bittensor API behaves differently from the docs and the workaround isn't obvious
- something needs money, keys, Discord, or a VPS
- you've failed the same thing three times

## Honesty rules
- Don't mark a task done if tests are skipped, mocked away, or failing.
- Don't paper over a failed testnet step with a simulated result. Label simulated results as simulated, everywhere.
- Every external claim in a doc or the pitch must link to its source. Unverified claims go in the "Claims to avoid" list in `docs/01_project_overview.md`, not in the pitch.

## Style of communication
Ronnie reads on a phone. Keep status updates short:
- what's done
- what's next
- anything blocking
- exact commands for him to run, in code blocks
