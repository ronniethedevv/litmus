# ROADMAP — Litmus

Status values: `todo` / `doing` / `done` / `blocked`. Update the status here **and** log progress in PROGRESS.md.
Deadline: **Jan 12, 2027, 23:59 UTC+8 (16:59 WAT).** Aim to finish by **Jan 10**; Jan 10–12 is buffer.

---

## Phase 0: Ground truth on tools (Dec 1–3)
**Goal:** confirm every external assumption before building on it.

| ID | Task | Acceptance | Status |
|---|---|---|---|
| P0-T01 | Scaffold repo: pyproject (core/dev/chain/llm extras), ruff, pytest, `litmus/config.py` with spec §9 params, `.env.example`, `.gitignore` (models/, .env, wallets) | `pytest -q` and `ruff check .` pass on an empty test | done |
| P0-T02 | `scripts/setup_cloud.sh` that installs core+dev in under 5 minutes | Script runs clean in a fresh cloud session | done |
| P0-T03 | Install `bittensor` v11 in a separate venv or extra. Record the exact version. Confirm by introspection: `bt.http_auth.sign/verify`, `bt.ServeAxon`, the subtensor/metagraph classes, the `set_weights` signature, and whether weight commit-reveal and a burn option exist | PROGRESS.md "API notes" lists each call with its signature and the source checked | done |
| P0-T04 | Use the Bittensor MCP and the migration guide to confirm the btcli v11 commands for: wallet create, testnet balance, subnet burn-cost, subnet create, start-call/activation, hotkey register, serve-axon, hparams get/set | A command cheat-sheet goes into `scripts/deploy/COMMANDS.md`, each command marked "verified via --help" or "from docs only" | done |
| P0-T05 | Confirm the Qwen2.5-0.5B-Instruct Q8_0 GGUF (and the F16 source if custom quant mixes need it). Install llama-cpp-python from the CPU wheels. Write `scripts/fetch_models.sh`. Measure CPU throughput. Check that llama.cpp quantize (tensor-type overrides) and LoRA loading run on CPU, and propose the cheapest way to build secret substitutes (D1) | Timings in PROGRESS.md; substitute-generation proposal; proposed K, B, max_tokens, N and deadline so one epoch's decoy compute is ≤ 50% of the deadline on 4–8 vCPU (D4) | done |
| P0-T06 | Check audit tooling: try `pip install model-equality-testing`; read the `sunblaze-ucb/llm-api-audit` structure. Decide whether to depend on the package or reimplement Hamming-MMD (around 100 lines) | Decision recorded with its reason | done |
| P0-T07 | Write the "Waiting on Ronnie" list: get test TAO (Discord #testnet-faucet, or `btcli wallet faucet --network test` if v11 supports it), check `burn-cost --network test`, choose a VPS | List in PROGRESS.md with exact commands | done |

**Gate 0:** API notes complete, models run on CPU, tooling decision made. Summarise for Ronnie and wait for approval.

---

## Phase 1: Decoys, gateway, scoring, simulator (Dec 3–11), the core of the score
| ID | Task | Acceptance | Status |
|---|---|---|---|
| P1-T01 | `protocol/` models: AuditTask, AuditVerdict, EpochSchedule, Commitment | Round-trip JSON tests | done |
| P1-T02 | `scoring/skill.py`: clip, logloss, own-share baseline (D2), raw skill, EMA of raw skill, weights ∝ max(0, EMA) (D3), all-zero fallback | Spec §5.3 worked example reproduced exactly (A 49.5 / B 27.6 / C 23.0 / D 0 / E 0); 100% branch coverage | done |
| P1-T03 | Decoy server with per-epoch secret substitutes and variants honest / quantized / perturbed / other_family / mixed(p); seeded serving settings | Integration test: each variant answers OpenAI-style requests; substitutes differ every epoch | done |
| P1-T04 | Evader (spec §2.3) and latency_masked variants | Tests: repeated prompt → honest; normal traffic → substitute; masked latency within ±15% of honest | done |
| P1-T05 | Gateway: opaque per-miner tokens, budget with 429, response normalisation | Test: the same decoy gets different tokens for different miners; the 121st request returns 429 | done |
| P1-T06 | **Leak test:** an automated script that tries to classify the variant from fields constant by design: headers, IDs, `model`, system fingerprint, prompt-token usage, error bodies (D7) | Classifier is at chance (report the accuracy and CI in results/) | done |
| P1-T07 | Reference miner engine: Hamming-MMD MET, stealthy prompt pool and pacing, calibration fitted on a local sim | Offline: AUROC vs honest/substituted decoys reported in results/ (no target; report what we get) | done |
| P1-T08 | Adversarial miners: lazy, random, copier, naive_repeat, timing_only | Each runs in the sim | done |
| P1-T09 | `sim/run.py`: N miners × E epochs, outputs per-epoch skill, EMA and weights as CSV + PNG | 50-epoch run committed to results/; honest > naive_repeat and honest > timing_only on masked decoys (no order between those two); lazy/random/copier ≈ 0; test: a uniformly random miner ends at ≈ 0 after 50 epochs (D3); check the provisional evader burst, benchmark list and variant mix (D5) | done |
| P1-T10 | Commitment and reveal, plus `verify_schedule.py` for miners | Test: tampering with the schedule fails verification | done |

**Gate 1:** the sim results match spec §6 predictions; the reviewer subagent's attack pass is logged. Approval.

---

## Phase 2: Chain integration on localnet or straight to testnet (Dec 11–17)
| ID | Task | Acceptance | Status |
|---|---|---|---|
| P2-T01 | `chain/auth.py`: btauth/1 sign/verify wrappers, nonce and replay store, caller policy (registered, plus validator permit for /audit) | Tests: unsigned → 401, wrong receiver → 401, tampered body → 401, replay → 401, non-validator caller → 403 | done |
| P2-T02 | Miner server: POST /audit (signed), runs the engine asynchronously, returns signed verdicts | Local end-to-end with fake keys | done |
| P2-T03 | Validator loop wired to the metagraph (miner discovery via published endpoints) and `set_weights` | Dry-run mode prints the weights it would set | done |
| P2-T04 | Try a localnet (`localnet.sh` from the local-development guide). If it can't run in the cloud session or the VPS within half a day, skip to Phase 3 and record why | Either a localnet epoch completes, or a documented skip | done (documented skip) |
| P2-T05 | docker-compose: validator+decoys+gateway, 5 miners (3 honest variants with different prompt pools/seeds, 1 naive_repeat, 1 lazy) | `docker compose up` runs a full offline epoch with chain calls stubbed | done |

**Gate 2:** end-to-end epoch works, signed and verified. Approval.

---

## Phase 3: Testnet (Dec 17–27)
| ID | Task | Acceptance | Status |
|---|---|---|---|
| P3-T01 | Deploy scripts for the VPS: install, fetch models, create testnet wallets (owner, validator, 5 miners), print the funding instructions | Ronnie can follow `scripts/deploy/README.md` from a phone over SSH | done |
| P3-T02 | Register the subnet on testnet; record the **NetUID**; activate emissions if v11 needs a start call; set hyperparameters (tempo awareness, weights rate limit, commit-reveal if available) | NetUID in PROGRESS.md and README | scripts ready, live run pending |
| P3-T03 | Register the validator and miners; publish the miner endpoints | Metagraph shows them all | scripts ready, live run pending |
| P3-T04 | Run for at least **72 hours**. Export per-epoch scores, on-chain weights and incentive from the metagraph | results/testnet_* committed | todo |
| P3-T05 | Consistency check: compare live testnet incentive ranking with the sim's prediction for the same miner mix | Short report: does the observed match the predicted? Explain any gaps | todo |
| P3-T06 | Field test (D30): two Hugging Face-hosted real endpoints (genuine q8_0, swap q4_0) in the live run; truth sealed on chain before the run | `results/<date>_field_test.json` with the seal checked | scripts ready (docs/FIELD_TEST.md) |

**Gate 3:** live run results plus consistency report. Approval.

---

## Phase 4: Product layer and polish (Dec 27–Jan 4)
| ID | Task | Acceptance | Status |
|---|---|---|---|
| P4-T01 | Leaderboard page: miner skill over time, attack demos, decoy commit/reveal log; real-endpoint trust table if available | Static HTML builds from the store | done (private; real-endpoint table waits for P4-T02) |
| P4-T02 | Optional real endpoints: 2–3 OpenRouter open-weight model providers for the claimed model family (needs Ronnie's key and a small budget); unscored | Trust scores shown with statistical wording | plumbing done; real-API **pilot** after the live run (D29): needs an OpenRouter key and a 7–8B model sold by 2+ providers |
| P4-T03 | Audit API stub: `GET /trust/{endpoint_id}` | Documented in README | done (GET /trust, /trust/{id}) |
| P4-T04 | Mechanism write-up: `docs/MECHANISM.md` for judges, a shorter judge-facing version of docs/02 with the sim plots | Done | draft (live numbers pending) |
| P4-T05 | Stretch, only if ahead: second mechanism (Bittensor supports multiple mechanisms per subnet). Canary-leak detection, or tool-call tampering detection with decoys that leak or tamper | Only after everything above is done | todo |

---

## Phase 5: Submission (Jan 4–10)
| ID | Task | Acceptance | Status |
|---|---|---|---|
| P5-T01 | README: problem, how it works, quickstart, testnet NetUID, results, limitations, pre-existing-code disclosure (none expected) | Done | draft (live numbers pending) |
| P5-T02 | Demo video script (3–5 min): problem → decoy mechanism → live testnet → gamers earn zero → leaderboard → GTM | Script in docs/ | draft (live numbers pending) |
| P5-T03 | Pitch / GTM summary (docs/PITCH.md, plus slides if time) | Every number links to results/ or a reference | draft (live numbers pending) |
| P5-T04 | Final checklist run (docs/06) and the HackQuest form text | All boxes ticked | draft (docs/SUBMISSION.md) |

**Buffer: Jan 10–12.**


## Proposed after the live run (needs approval)
- Tool-call, truncation and ignored-settings decoys; report quality impact alongside difference (see PROGRESS open questions, 2026-12-04).
