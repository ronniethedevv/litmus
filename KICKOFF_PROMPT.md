# Kickoff prompt — paste this as the first message in a new Claude Code session

---

You're starting a new project in this repo: **Litmus**, a Bittensor subnet entered in Track 1 ("Build a Subnet") of the 2026 Bittensor Global Hackathon. Miners act as independent auditors of paid AI APIs. They detect when an endpoint serves a different model than it advertises: quantized, swapped, partly routed to a cheaper model, or evasive when it spots an audit. The validator runs decoy endpoints whose substitution it controls, so it knows the right answer. Miners are scored by log-loss skill against a baseline, and paid in proportion to that skill.

The deadline is **Jan 12, 2027, 23:59 UTC+8 (16:59 my time, WAT)**. We aim to finish by Jan 10.

## Read before doing anything
Read these in order, completely: `CLAUDE.md`, `AGENTS.md`, `docs/01_project_overview.md`, `docs/02_mechanism_spec.md`, `docs/03_architecture.md`, `docs/04_code_standards.md`, `docs/05_ai_workflow.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, `docs/06_submission_checklist.md`.
Then reply with:
1. a 5-line summary of the mechanism, in your own words
2. anything in the docs that is contradictory, ambiguous or likely wrong
3. the Phase 0 plan

Wait for my "go" before writing code.

## Non-negotiables (repeated from CLAUDE.md, because they matter most)
- **Bittensor v11 only.** There's no Axon, Dendrite or Synapse. Use our own FastAPI/httpx with `bt.http_auth` (btauth/1) and `bt.ServeAxon`. Check every SDK and btcli call against the installed package and the Bittensor MCP (`.mcp.json`) or https://www.bittensor.com/docs/migration, and record it in PROGRESS.md → API notes. If you catch yourself writing v10 code, stop and rewrite it.
- **docs/02 is the source of truth for the mechanism.** Propose changes; don't make them.
- **No invented numbers.** Every metric comes from `results/` or a cited reference.
- **The core runs without a chain.** Only `litmus/chain/` imports bittensor.
- **CPU only.** Small GGUF models through llama-cpp-python. Install it from the prebuilt CPU wheel index; don't compile from source.
- **Testnet wallets only.** Never commit keys.
- **One task ID at a time.** Tests and lint must pass before a task counts as done. Update PROGRESS.md after every task.
- **Phase gates.** When a phase's acceptance checks pass, start a fresh reviewer subagent to attack the mechanism and code using docs/02 §6. Then send me a short summary and **wait for my approval**.

## My situation (plan around it)
- I work **from my phone** in Claude Code cloud sessions. Keep updates short and mobile-readable. Give me commands I need to run as copy-paste code blocks.
- No GPU, and no always-on local machine. Long-running testnet processes will run on a **CPU VPS** I'll rent around Phase 3. You write the deploy scripts and a phone-friendly runbook; I run them over SSH.
- Anything needing me (Discord test TAO, VPS, API keys, demo recording) goes in PROGRESS.md → "Waiting on Ronnie" with exact steps. Meanwhile, carry on with tasks that don't depend on it.
- If a download or network call fails, check the cloud environment's network-access setting before blaming the code, and tell me which domain to allow (likely huggingface.co, pypi.org, abetlen.github.io, and the testnet websocket).

## Phase 0 (after my "go")
Do P0-T01 → P0-T07 from docs/ROADMAP.md:
1. **Scaffold** the repo: pyproject with core/dev/chain/llm extras, ruff, pytest, config.py holding every §9 parameter, .gitignore, .env.example. Make `scripts/setup_cloud.sh` work with the new pyproject.
2. **Bittensor v11 check-up:** confirm the installed version, `bt.http_auth.sign/verify` signatures, `bt.ServeAxon`, metagraph access, `set_weights`, and whether weight commit-reveal and a burn option exist. Also pin down the testnet tempo.
3. **btcli v11 cheat-sheet** (`scripts/deploy/COMMANDS.md`): wallet create, balance, burn-cost, subnet create, activation/start-call, register, serve-axon, hparams. Mark each one "verified via --help" or "docs only".
4. **Models:** confirm the Qwen2.5-1.5B-Instruct GGUFs (Q8_0, Q3_K_M, Q2_K) and the 0.5B Q8_0. Write `scripts/fetch_models.sh`. Run a short CPU generation on each and log the timings.
5. **Audit tooling:** try `pip install model-equality-testing` and look at `sunblaze-ucb/llm-api-audit`. Decide whether to depend on the package or write our own Hamming-kernel MMD test, and record why.
6. **Waiting-on-Ronnie list** with exact commands: test TAO request, the burn-cost check, VPS spec.

Close the phase with Gate 0: API notes table filled in, models running on CPU, tooling decision recorded, reviewer subagent pass, then a summary for me. Stop and wait.

## Order of work after that
Phase 1 (decoys, gateway, scoring, simulator) is where most of the score comes from. The spec §5.3 worked example must be reproduced exactly as a unit test (A 49.5% / B 27.6% / C 23.0% / D 0 / E 0). The 50-epoch simulation has to show honest auditors earning, and the lazy, random and copier miners earning about zero. On masked decoys it should also show naive_repeat and timing_only doing worse than the honest auditors. Don't start chain work until Gate 1 is approved.

Start now by reading the files and replying with the summary, the issues you see, and the Phase 0 plan.
