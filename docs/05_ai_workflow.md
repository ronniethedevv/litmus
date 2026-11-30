# 05 — AI workflow rules

1. **Spec first.** Read the relevant section of docs/02 before coding anything that touches decoys, assignments or scoring. Quote the section number in the commit message.
2. **Check Bittensor APIs, never assume them.** For each new SDK or btcli call:
   - look it up in the installed package (`help()`, `inspect.signature`), the MCP server, or the migration guide
   - wrap it in `litmus/chain/`
   - add a note to PROGRESS.md → "API notes", with the call and the source you checked it against
3. **Watch for v10 code.** If generated code mentions `Axon`, `Dendrite`, `Synapse`, `bt.subtensor(` in lowercase, or `bt.wallet(` in lowercase, it's v10. Rewrite it.
4. **Simulate before chain.** Every mechanism change goes through `litmus/sim` first. The chain is only for proving the system runs.
5. **Phase gates.** At the end of each phase:
   - run the acceptance checks in ROADMAP.md
   - start the reviewer subagent (see AGENTS.md)
   - post a short summary for Ronnie with the results, the files changed, the reviewer's findings, and the next phase plan
   - wait for approval
6. **Scope discipline.** Anything outside the current task goes in PROGRESS.md → Backlog. Don't build it.
7. **Human tasks.** When something needs Ronnie (Discord, VPS, keys, video), put it in PROGRESS.md → "Waiting on Ronnie" with exact copy-paste commands, then carry on with tasks that don't depend on it.
8. **Context hygiene.** Long docs (llms-full.txt, papers): search them, don't load them whole. Summarise what you learn into PROGRESS.md → API notes, so later sessions don't have to re-read.
