# CLAUDE.md — Litmus (working name)

You are building **Litmus**, a Bittensor subnet where miners act as independent auditors of paid AI APIs. They detect when an endpoint serves a different model than the one it advertises: a quantized, swapped, or partly substituted model, or one that only behaves honestly when it detects an audit.

This is a **Track 1 ("Build a Subnet") entry** for the 2026 Bittensor Global Hackathon. Submissions close **Jan 12, 2027, 23:59 UTC+8**, which is **16:59 in Lagos (WAT)**.

## Read these first, in this order
1. `docs/01_project_overview.md`: what we're building and why, plus how it maps to the judging criteria
2. `docs/02_mechanism_spec.md`: the incentive mechanism. **This is the source of truth.** It's worth 30% of the score.
3. `docs/03_architecture.md`: components, data flow, repo layout
4. `docs/04_code_standards.md`
5. `docs/05_ai_workflow.md`: how you work in this repo
6. `docs/ROADMAP.md`: phases, task IDs, acceptance criteria
7. `docs/PROGRESS.md`: current status, decisions, open questions. Update it after every task.
8. `docs/06_submission_checklist.md`

## Hard rules (never break these)
1. **Bittensor v11 only.** v11 has **no** `bt.Axon`, `bt.Dendrite`, `bt.Synapse`, `bt.StreamingSynapse` or `bt.SubnetsAPI`. Your training data is mostly v10 code, so don't write it.
   - Networking: write our own FastAPI server and httpx client.
   - Authentication: `bt.http_auth.sign` / `bt.http_auth.verify` (the btauth/1 signed-request scheme).
   - Endpoint publishing: `bt.ServeAxon(netuid=..., ip=..., port=...)`.
   - **Before you use any Bittensor API, check it against the installed package** (`python -c "import bittensor as bt; help(bt.X)"`) and against the docs or MCP listed below. If the docs and the package disagree, the package wins. Record the disagreement in PROGRESS.md.
2. **The mechanism spec is law.** If the code needs to change the mechanism, stop. Propose the change in PROGRESS.md under "Open questions" and wait for approval.
3. **Never invent numbers.** Every metric in the README, docs, pitch or demo must come from a script output committed to `results/`, or from a cited source in the references list in `docs/02_mechanism_spec.md`.
4. **Testnet wallets only.** Never create, read or ask for mainnet keys. Never commit wallet files, `.env` or anything under `~/.bittensor`.
5. **Phase gates.** Finish the tasks of one phase, run the phase's acceptance checks, summarise the results, then **stop and ask Ronnie to approve** before starting the next phase.
6. **Small, verifiable steps.** Work one task ID at a time. Every task ends with passing tests (`pytest -q`) and lint (`ruff check .`).
7. **Keep the chain out of the core.** The decoys, scoring and simulator must run with no blockchain at all. Only the `litmus/chain/` package imports `bittensor`.
8. **No AI attribution anywhere:** no Co-Authored-By trailers, no 'Generated with Claude Code' lines, no claude.ai session links in commits, PRs, code comments or docs.
   - **Commit author:** always `RONNIE <102187721+ronniethedevv@users.noreply.github.com>`. Run `git config user.name "RONNIE" && git config user.email "102187721+ronniethedevv@users.noreply.github.com"` at the start of every session, before the first commit (the cloud default author is "Claude").

## Environment facts
- Ronnie works **phone-first in Claude Code cloud sessions**. Assume no local GPU and no always-on local machine. Long-running miner and validator processes for testnet go on a **CPU VPS**. You write the deploy scripts; Ronnie runs them.
- Everything must run on **CPU**. The models are small GGUF files served with `llama-cpp-python`. Install it from the prebuilt CPU wheels so it doesn't compile from source (`--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`); confirm that index still works.
- Python 3.12. The package manager is `uv` if it's available, otherwise `pip` with a venv. The project is managed with `pyproject.toml`.
- If a download fails (Hugging Face, PyPI, the testnet websocket), check the cloud environment's network-access setting before debugging the code.

## Reference sources (use these, not memory)
- Bittensor MCP server: `https://bittensor-mcp.flamewire.io/mcp`, configured in `.mcp.json`
- Full docs dump: `https://bittensor.com/llms-full.txt`. It's very large, so search it rather than reading it all.
- v10 → v11 migration guide: `https://www.bittensor.com/docs/migration`
- Local chain for development: `https://bittensor.com/docs/guides/local-development` (`localnet.sh` comes with a proof-of-work faucet)
- Testnet subnet creation cost: `btcli subnets create-cost -n test` (`subnets burn-cost <netuid>` is the hotkey registration cost). See `scripts/deploy/COMMANDS.md`.
- Audit methods: Gao et al., "Model Equality Testing", ICLR 2025 (arXiv 2410.20247; there may be a `model-equality-testing` package on PyPI); Cai et al., `sunblaze-ucb/llm-api-audit` (arXiv 2504.04715); the rank-based uniformity test (arXiv 2506.06975)

## Definition of done for the whole project
See `docs/06_submission_checklist.md`. In short:
- an open-source repo with setup docs
- a subnet running on testnet with its NetUID recorded
- a simulation and live testnet results that show honest auditors earning and gamers earning nothing
- a demo video script
- a written pitch and go-to-market summary
