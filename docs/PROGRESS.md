# PROGRESS — Litmus

## Current phase
Phase 1 (Gate 0 approved 2026-11-30). P1-T01–T06 and T08 done; **T07 and T09 in progress**; T10 todo.

## Handover (read this first if you are picking the project up cold)
*Last updated 2026-11-30. Keep this section current whenever work stops mid-task.*

**Where we are**
- P1-T07 (reference miner): the method is decided as RUT (D18), with the substitute ladder (D15) and B = 30 (D17). Outstanding: the full-size RUT comparison (`scripts/eval_rut.py` → `results/<date>_rut_eval.json`). It chooses the reference-cache size m and the shipped calibration `litmus/miner/engines/calibration_default.json`, which doesn't exist yet. Write it from the chosen combo's `calibration_all_audits` (RUT log-rank unless the comparison says otherwise; get Ronnie's OK if the result contradicts D18). Then mark T07 done.
- P1-T09 (simulator): code done and tested on a synthetic world (`litmus/sim/run.py`, `scripts/run_sim.py`). Outstanding:
  1. the official 50-epoch run on the real-model world: `python scripts/run_sim.py --world bank --epochs 50 --seed 1 --tag main`
  2. extra seeds, so no single seed carries the result
  3. the sybil scenario (§6 row 4)
  4. the D5 checks (evader burst threshold, variant mix; the benchmark-prompt list is still in the backlog)
  5. verify every ROADMAP acceptance item against the output files
  Results are SIMULATED and must be labelled so.
- P1-T10 (commit/reveal + `verify_schedule.py`): todo. `litmus/validator/assign.py` already derives schedules from HMAC(seed, block hash) (D11). T10 adds the Commitment/Reveal flow (`litmus/protocol` has the models) and the miners' verification script.
- Then Gate 1: fresh reviewer subagent against §6, a summary for Ronnie, wait for approval.

**Large local artefacts NOT in git (rebuild in a new environment; about 4–5 h on 4 vCPU)**
1. `bash scripts/setup_cloud.sh`, then `uv pip install -e '.[llm]' --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --index-strategy unsafe-best-match`, and `uv pip install gguf`
2. `scripts/fetch_models.sh --with-fp16` (Q8_0 + FP16, about 2 min)
3. `python scripts/build_sample_banks.py` (ref cache plus first-calibration banks, about 1 h) → `models/tmp/banks/`
4. `python scripts/score_banks_loglik.py` (about 30 min)
5. `python scripts/build_pilot_banks.py`, then `python scripts/score_banks_loglik.py models/tmp/banks_pilot` (about 30 min)
6. `python scripts/build_full_banks.py` (about 35 min) → `models/tmp/banks_full/`
7. `python scripts/gen_extra_refs.py` (about 30 min), then `python scripts/score_banks_rut.py` (about 50 min), then `python scripts/eval_rut.py`
Banks are random samples, so a rebuild gives statistically equivalent but not identical numbers. The committed `results/*.json` are the record.

**Working agreements (from Ronnie)**
- No AI attribution anywhere (CLAUDE.md rule 8).
- At each approved phase gate: open a PR from the work branch into `main` and merge it yourself (regular merge commit), then restart the work branch from `main`. Don't merge mid-phase.
- Ronnie is phone-first: short updates, copy-paste commands in code blocks.
- Never present synthetic or simulated numbers as measurements. Wait for thorough confirmation before calling results final.

**Environment gotchas seen so far**
- The bittensor MCP server presents an unverifiable certificate (D8): use the package, `btcli --help` and llms-full.txt.
- github.com (llama.cpp releases) and arxiv.org were blocked from the cloud session. Everything here uses pip packages only. Ronnie can upload papers.
- Background job chains: don't wait with `pgrep -f <name>` inside a shell whose own command line contains `<name>` (it matches itself and waits forever).
- `ruff format` rewraps code, so later scripted string replacements must match the formatted text.
- Don't use Python's `hash()` in tests (it's randomised per process).

## Status log
| Date | Task | Result | Notes |
|---|---|---|---|
| 2026-11-30 | P0-T01 | done | pyproject (core/dev/chain/llm extras, hatchling), ruff, pytest, mypy (strict on config/scoring/protocol), `litmus/config.py` with every §9 parameter plus validation, `.env.example`, `.gitignore`. 10 tests pass, ruff and mypy clean |
| 2026-11-30 | P0-T02 | done | `scripts/setup_cloud.sh` makes a Python 3.12 venv with uv and installs core+dev. Fresh run after `uv cache clean`: 2.2 s |
| 2026-11-30 | P0-T03 | done | bittensor 11.3.7 introspected; API notes filled; btauth/1 round-trip verified offline; testnet tempo and commit-reveal answered (see API notes) |
| 2026-11-30 | P0-T04 | done | `scripts/deploy/COMMANDS.md`. All commands verified via `--help` on btcli 11.3.7; `create-cost` and `burn-cost` also run live. Found: subnet cost is `create-cost`, not `burn-cost`; no testnet faucet in btcli; activation is `hparams start`. MCP not used (D8) |
| 2026-11-30 | P0-T06 | done | Decision: reimplement Hamming-MMD in numpy (see Decisions). Package inspected without running it; llm-api-audit not readable from this session (GitHub blocked) |
| 2026-11-30 | P0-T07 | done | 'Waiting on Ronnie' rewritten with exact commands: VPS first, then wallet, test TAO, cost check |
| 2026-11-30 | P0-T05 | done | See 'P0-T05 measurements' below. Claimed model Q8_0 (676 MB) + FP16 (1.27 GB) fetched; llama-cpp-python 0.3.38 from the CPU wheel (no compile). Throughput, substitute build costs and serving-numerics effects measured; proposals in Open questions |
| 2026-11-30 | P1-T01 | done | `litmus/protocol`: AuditTask/AuditBatch, AuditVerdict/VerdictBatch, ScheduleEntry/EpochSchedule (labels, canonical JSON for review m9), Commitment/Reveal with `compute_h_seed` (D11). Frozen, extra fields forbidden, consistency validators (D10 per-task LoRA, real endpoints unlabelled). 27 new tests, 100% branch coverage on protocol, mypy strict clean |
| 2026-11-30 | P1-T02 | done | `litmus/scoring/skill.py`: clip, log loss, own-share baseline (D2), raw skill, missing = 0.5, EMA of raw skill, update over the audited subset only (D12), weights ∝ max(0, EMA) with uniform fallback. §5.3 reproduced in a test (A 49.5 / B 27.6 / C 23.0 / D 0 / E 0; D's skill is 1e-16 from float rounding). 100% branch coverage. Baseline updated to D14 (m1 approved) |
| 2026-11-30 | P1-T03 | done | Risk check first: hot-swapping per-task LoRAs on one loaded model reproduces separate-instance outputs exactly (0/6 differ, interleaved, no stale state), swap ≈ 44 µs (results/2026-11-30_lora_hotswap.json), so D10 needs no extra memory. Built `litmus/decoys`: `Engine` seam (LlamaEngine real / FakeEngine for tests and sim), substitutes (seeded quant-mix rules + build via C API, random LoRA writer), variant routing (honest / perturbed / quantized / other_family / mixed(p) via a secret per-task RNG), OpenAI-compatible FastAPI server with one response builder for every variant. 10 unit tests + 1 real-model integration test (ran, not skipped: every variant answers; perturbed and quantized differ from honest at greedy; honest is unchanged after swaps). Evader and latency masking: P1-T04 |
| 2026-11-30 | P1-T04 | done | `decoys/evader.py`: §2.3 detector per opaque endpoint (repeat R=3 in W=600 s on normalised prompt, n>1, benchmark hash, burst), injectable clock; evader serves honest when audit-like, else quant mix + task LoRA. `decoys/latency.py`: honest latency profile learned online (least squares on prompt/completion tokens, ratio fallback, warmed up at epoch load), masked responses padded to a sampled honest latency outside the engine lock. Real model: substitutes were first 14–15% *slower* than honest because of adapter compute, so padding couldn't hide them (31/32 unmaskable). Fix (builder decision below): honest answers go through an all-zero LoRA, which is output-identical (0/12 differ). After the fix, masked/honest latency = 0.98 (perturbed) and 1.02 (quantized); unmasked = 0.93 / 0.92 (results/2026-11-30_latency_mask.json; 16 requests per condition, SE ≈ 3–4%). 27/32 masked responses were already at or above their sampled target. Fake-engine tests: masked within ±15%, unmasked control outside it |
| 2026-11-30 | P1-T05 | done | `litmus/gateway`: opaque 192-bit tokens per (miner, task) mapped to a decoy farm token or a real upstream (never shown to miners); budget charged per choice (`n` can't bypass B), 31st request → 429, failed upstream calls still charged, rejected requests not charged; D9: temperature clamped to ≥ T_min, client seed replaced, max_tokens capped; M3: prompt cap (413, `max_prompt_tokens` = 512, provisional) and per-miner fair queuing (1 in flight per miner); responses rebuilt from choice text only, with fresh id, constant model and fingerprint, normalised finish_reason, usage recomputed with the claimed tokenizer (`gateway/tokens.py`, vocab-only load), no upstream headers, one fixed error body per status. Tests: decoy and real responses have identical fields and headers; 100% branch coverage on gateway |
| 2026-11-30 | P1-T06 | done | `litmus/sim/leak.py` + `scripts/leak_test.py`: real gateway → decoy farm on the real model (40 decoys from the spec mix, half of substitutes latency-masked) plus 10 mock real endpoints with provider-specific ids/headers/models/usage. Per endpoint: 4 OK requests, a 400, a 413 and a 429. Features: headers, id shape, object, model, fingerprint, created offset, prompt tokens per prompt, key sets, error status/body/headers (D7 exclusions: text, length, finish_reason, latency). Lookup-table classifiers per feature and jointly, grouped 5-fold CV. Result (results/2026-11-30_leak_test.json): honest-vs-substituted 0.675 vs chance 0.675 (95% CI 0.618–0.727, p = 0.53); variant 0.325 vs 0.325 (p = 0.52); decoy-vs-real 0.800 vs 0.800 (p = 0.53). Every field has one value across all variants and sources. A first run found `created` stamped at response time (slight timing channel: variant 0.332 vs 0.325, n.s.); fixed by stamping request arrival time, then re-run. A planted header leak is caught at 100% accuracy (power test). Limit: field level only, in-process transport; content and latency differences between decoys and real endpoints remain (review M4) |
| 2026-11-30 | P1-T07 | doing (needs decision) | Library done (Hamming-MMD with MET same-prompt normalisation and a two-sided fallback at 1 sample/prompt; likelihood test; calibration; prompt pool and pacing; ref cache; auditor). Real-model evaluation on 26 decoy instances: **the D10 substitutes as calibrated so far (LoRA b_std 0.002–0.01, light quant mixes) are undetectable at B ≤ 60**. Spec-mix AUROC 0.38–0.61 for both tests, skill ≈ 0 (results/2026-11-30_reference_miner_eval.json, *_loglik.json). Effect sizes are 0.02–0.04 nats/token vs a 0.19–0.24 per-sample sd, so detection would need about 400 samples (results/2026-11-30_substitute_effect_sizes.json). Pilot with stronger substitutes (2 instances each): Q4_0-all −0.25, secret Q3_K_M mix −0.13 to −0.19, LoRA 0.02 −0.04, 0.05 −0.33 to −0.42, 0.1 −2.2 (gibberish, dropped). Likelihood test at 1 sample/prompt, B = 30: AUROC quantized 1.00, LoRA 0.05 1.00, LoRA 0.02 0.63, mixed p 0.5 / 0.3 / 0.1 = 0.86 / 0.73 / 0.55; spec-mix 0.94 and expected skill 0.49 nats/task with LoRA 0.05 (0.81 / 0.18 with 0.02). MMD on the same audits: 0.80 / 0.30 (results/2026-11-30_reference_miner_eval_loglik_pilot.json, *_pilot.json). Honest false-positive rate at p ≤ 0.05: 0–15% (20 audits per cell) |
| 2026-11-30 | P1-T08 | done | `litmus/sim/env.py`: simulated endpoints answer with per-sample (log-likelihood, log-rank) scores drawn from scored real-model banks (`BankWorld`) or Gaussians (`SyntheticWorld`, tests). Decoy routing reuses production logic (real `AuditDetector` for evader, per-request mixed coin, D15 ladder by lora_seed), budget enforced like the gateway, latency from the measured honest profile and substitute ratio (results/2026-11-30_latency_mask.json). `litmus/miner/adversarial`: RutAuditor (reference, D18), Lazy, RandomMiner, Copier (peer vector by position), NaiveRepeat (one prompt, burst; trips the evader), TimingOnly (faster than own median = substituted). Tests: all run within budget; honest separates substitutes; naive_repeat gets honest answers from evaders after the 3rd repeat and scores them lower than the stealthy auditor; timing_only works unmasked and loses its signal when masked; copier copies. A real-bank run test activates when banks_full is scored |

## Decisions
| Date | Decision | Reason | Approved by |
|---|---|---|---|
| 2026-11-30 | Track 1 (Build a Subnet), black-box LLM API auditor with decoy ground truth | Biggest prize pool; ground truth fits a 30%-weighted mechanism; existing verified-inference subnets (SN53, SN96, SN2, SN28) verify their own miners, not third-party APIs | Ronnie |
| 2026-11-30 | Bittensor v11, own HTTP + btauth/1 | v11 removed Axon/Dendrite/Synapse; the subnet template is archived | Ronnie |
| 2026-11-30 | Pay linear in skill (no rank/top-k) | Rank payouts push forecasters to exaggerate (arXiv 2101.01816) | Ronnie |
| 2026-11-30 | D1. Secret per-epoch substitutes. Each epoch the validator generates substitutes nobody can rebuild from public files: custom quant mixes (llama-quantize tensor-type overrides) and small seeded weight perturbations or random LoRA adapters of the claimed model, plus an optional other-family model. Only the claimed model is a public reference. Honest decoys vary serving settings (threads, batch, context) so outputs aren't byte-identical to a miner's local copy | With a small public substitute set, miners could run every substitute locally and identify it from one greedy answer. That trivialises decoys, doesn't carry over to real endpoints, and separates decoys from real endpoints | Ronnie |
| 2026-11-30 | D2. Skill baseline = each miner's own share of cheaters among its scored tasks | An epoch-wide π lets a lazy constant reporter score positive when its own task mix differs from π | Ronnie |
| 2026-11-30 | D3. EMA the raw (unclipped) skill; weight ∝ max(0, EMA). Sim test: a uniformly random miner ends at ≈ 0 after 50 epochs | Clipping each epoch before the EMA biases noisy miners upward, because lucky epochs count and unlucky ones don't | Ronnie |
| 2026-11-30 | D4. Claimed model = Qwen2.5-0.5B-Instruct Q8_0. Miners precompute and cache reference samples. K, B, max_tokens, miner count and deadline are re-proposed after P0-T05 so one epoch's decoy compute uses ≤ 50% of the audit deadline on a 4–8 vCPU VPS | The old budget (~384k decoy tokens per epoch on a 1.5B model) can't fit a 45-min deadline on CPU | Ronnie |
| 2026-11-30 | D5. Burst threshold, benchmark prompt list source and variant mix: provisional values in docs/02, checked in the Phase 1 sim | They were undefined | Ronnie |
| 2026-11-30 | D6. Citations: shadow-API figures cited to arXiv 2603.01919 directly (not dev.to); Dragos cited to its blog URL; malicious-router study = arXiv 2604.08407. All added to docs/02 §10 | Primary sources only | Ronnie |
| 2026-11-30 | D7. Small fixes: honest > naive_repeat and honest > timing_only (no order between the two); Python 3.12 via uv; pytest-cov in dev deps; the leak test checks only fields that are constant by design | Consistency between docs; tooling needs; completion length and content are real model signals, not leaks | Ronnie |
| 2026-11-30 | P0-T06. Reimplement the Hamming-kernel MMD test in numpy (`litmus/miner/engines/met_mmd.py`, about 100 lines), following Gao et al. (arXiv 2410.20247). Don't depend on the `model-equality-testing` package. Validate our statistic against the paper's definition with unit tests | `model-equality-testing` 0.0.2 (MIT) pulls in torch, the full CUDA stack (several GB) and matplotlib, but the part we need is about 60 lines of numpy: K(x,y) = number of equal token positions, zeroed across different prompts, diagonal-normalised, unbiased MMD estimate, plus a permutation p-value. Keeps miner installs small and CPU-only. `sunblaze-ucb/llm-api-audit` couldn't be read (GitHub is blocked for this session, except this repo); its paper (arXiv 2504.04715) is cited for context only | Builder (P0-T06; Ronnie may override) |
| 2026-11-30 | D9 (Gate 0 C1). The gateway clamps every request's temperature up to T_min = 0.7 (provisional, tunable) and replaces any client `seed` with a secret per-request seed. This applies to decoys and real endpoints alike. Honest decoys vary serving numerics by toggling flash-attention per epoch (not KV-cache quantization) | Stops greedy exact-match from solving decoys without a statistical test, a skill that doesn't transfer to real GPU endpoints. Measured: varying threads/batch leaves outputs byte-identical (results/2026-11-30_serving_numerics.json) | Ronnie |
| 2026-11-30 | D10 (Gate 0 C2). Secret substitutes are per (miner, task): every substituted task gets its own seeded random LoRA, applied on top of the claimed model (`perturbed`) or on top of the epoch's shared quant mix (`quantized`) | Shared substitutes let colluders and sybils fingerprint outputs and pool labels or samples. A LoRA builds in ≤ 0.1 s, so it's cheap. Risk: needs adapter hot-swap on one loaded model (llama.cpp `llama_set_adapters_lora`), checked in P1-T03 | Ronnie |
| 2026-11-30 | D11 (Gate 0 M1). Seed-first commitment: before epoch block b the validator publishes H_seed = sha256(epoch ∥ seed ∥ salt), anchored on-chain via commitments (not a stretch goal any more). Labels, substitute recipes and the audited-miner subset are derived from HMAC(seed, block hash of b + δ), so the validator can't grind labels after seeing the randomness. Seed, salt and schedule are revealed after scoring | The old commitment proved no change afterwards, but not randomness, and it was published only on a validator-controlled page. Remaining limit: a validator can still leak labels to its own miner; documented as a known limit | Ronnie |
| 2026-11-30 | D12 (Gate 0 M2). Each epoch a PRF-chosen subset of at most N_max = 5 responsive miners is audited. Miners not audited keep their EMA unchanged that epoch | Decoy load must not grow with the number of registered hotkeys (τ0.0005 each on testnet) | Ronnie |
| 2026-11-30 | D13 (budget, Option A). K = 8, B = 30, max_tokens = 32, N_max = 5, deadline 45 min, tempo 360 (default). About 1,200 requests ≈ 48% of the deadline on 4 vCPU (results/2026-11-30_bench_cpu_mt32.json). Switch to Option B (tempo 720, deadline 100 min, B = 60) if P1-T07 shows B = 30 lacks power | Measured throughput | Ronnie |
| 2026-11-30 | D14 (Gate 0 m1). Baseline = loss of the best clipped constant: LL₀,i = −[π̂ ln c + (1−π̂) ln(1−c)] with c = clip(π̂). Identical to before when π̂ ∈ [0.02, 0.98] | With π̂ ∈ {0, 1} the old formula (entropy of the clipped share) let a constant 0.02/0.98 report beat the baseline | Ronnie |
| 2026-11-30 | P1-T04 builder decision: every honest answer (honest decoys, honest branch of mixed and evader) is served through an all-zero LoRA of the same rank on the same adapter-swap path. Implementation of §2.1/§6 row 7 within approved D9/D10, not a mechanism change | Without it, adapter compute made substitutes measurably slower than honest on the real model. The zero LoRA leaves outputs byte-identical (results/2026-11-30_zero_lora.json) and equalises the compute path | Builder (flag if you disagree) |
| 2026-11-30 | D15 (P1-T07). Substitute difficulty ladder (recalibrates D10): `quantized` = per-epoch secret mix on a Q4_0 or Q3_K_M base with seeded per-tensor overrides, plus a light per-task LoRA (b_std 0.002) to break cross-task fingerprints. `perturbed` = per-task LoRA with b_std drawn per task from {0.02 (hard), 0.05 (easy)}. `mixed(p)` unchanged | The first calibration (b_std 0.002–0.01, Q8_0-based mixes) was undetectable at B ≤ 60 (effects 0.02–0.04 nats/token vs 0.19–0.24 sd). The pilot ladder gives AUROC from 0.55 to 1.0 (results/2026-11-30_reference_miner_eval_loglik_pilot.json) | Ronnie |
| 2026-11-30 | D16 (P1-T07). The reference miner uses the likelihood test: mean per-token log-likelihood of endpoint samples under the local claimed model, two-sided permutation within prompts (the idea of arXiv 2506.06975), 1 sample per prompt. Hamming-MMD stays as an optional second engine | Pilot spec-mix AUROC 0.94 vs 0.80 for MMD on the same audits | Ronnie |
| 2026-11-30 | D17 (P1-T07). Keep Option A (B = 30) | B = 60 adds little on the hard rungs (LoRA 0.02: 0.63 → 0.65; mixed 0.1: 0.55 → 0.61) | Ronnie |
| 2026-11-30 | D18 (refines D16). The reference miner implements the published RUT procedure (arXiv 2506.06975, ICLR 2026): log-rank score under the local claimed model, randomised rank of each endpoint sample's score among m reference scores for its prompt, Cramér–von Mises test against Uniform[0,1]. Evaluated against the mean-log-likelihood test on the same audits; the reference cache size m is chosen from that evaluation | Faithful to the cited method; the paper found log-rank the most discriminative of five scores | Ronnie |
| 2026-11-30 | D8. Bittensor MCP server skipped for now; check APIs against the installed package, `btcli --help`, the migration guide and llms-full.txt. `.mcp.json` stays in place | bittensor-mcp.flamewire.io serves a Cloudflare Origin Certificate, which public clients can't verify (UNABLE_TO_VERIFY_LEAF_SIGNATURE) | Ronnie |

## API notes (verified Bittensor and tool calls)
| Call / command | Signature or usage | Checked against | Date |
|---|---|---|---|
| btcli | `subnets create-cost` = subnet cost; `subnets burn-cost <netuid>` = hotkey registration cost; `hparams start --netuid` = start call; `tx serve-axon --netuid --ip --port`; no faucet command (faucet is localnet-only). Full list in scripts/deploy/COMMANDS.md | btcli 11.3.7 --help + live testnet + llms-full.txt | 2026-11-30 |
| Package version | `bittensor==11.3.7` (pulls `bittensor-core 0.1.14`), Python 3.12; `btcli --version` = 11.3.7. Installed in `.venv-chain` via the `[chain]` extra | installed pkg (inspect) | 2026-11-30 |
| v10 names | `bt.Axon`, `bt.Dendrite`, `bt.Synapse`, `bt.StreamingSynapse`, `bt.SubnetsAPI` do not exist. `bt.subtensor` / `bt.wallet` exist only as **modules**; the classes are `bt.Subtensor`, `bt.Wallet` | installed pkg (inspect) | 2026-11-30 |
| `bt.http_auth.sign` | `sign(wallet, *, method, path, body=b'', receiver_ss58=None, nonce_ns=None) -> dict[str,str]`. Returns headers `X-Bittensor-{Hotkey,Nonce,Receiver,Signature,Version}`; adds `X-Bittensor-Crypto` only for non-sr25519. `path` must include the query string; every retry needs a fresh nonce. `wallet` = anything with `.hotkey` (a `Wallet`, or an object holding a `bittensor.sp_core.Keypair`) | installed pkg (inspect) + offline round-trip with //Alice and //Bob dev keys | 2026-11-30 |
| `bt.http_auth.verify` | `verify(headers, body, *, method, path, self_hotkey_ss58, expected_crypto_type=None, max_age=10.0, allowed_skew=2.0, require_receiver=True, nonce_store=None, now_ns=None) -> Caller(hotkey_ss58, nonce_ns, crypto_type)`. Raises `AuthError` subclasses `MalformedAuth`, `WrongReceiver`, `StaleRequest`, `BadSignature`, `ReplayedRequest`. **No implicit sr25519 fallback:** pass `expected_crypto_type=bt.CRYPTO_SR25519` or call `configure_verifier` first. Hash the raw body before parsing. `InMemoryNonceStore` provided. Protocol `btauth/1`, version 1 | installed pkg (inspect) + offline test: tampered body → BadSignature, wrong receiver → WrongReceiver, replay → ReplayedRequest | 2026-11-30 |
| Intents + execution | Chain writes are intent objects run with `client.execute(intent, wallet)` (also `plan`, `preflight`). Client: `bt.Subtensor(network='finney')` (sync and async; `bt.Subtensor('test')` for testnet), plus `bt.SyncClient` / `bt.Client` | installed pkg (inspect) | 2026-11-30 |
| `bt.ServeAxon` | `ServeAxon(netuid, ip, port, protocol=4, version=1)`. Publishes ip:port on chain and starts no server. The hotkey must be registered; subject to `serving_rate_limit` (default 50 blocks). `ServeAxonTls` and `ResetAxon` also exist | installed pkg (inspect) | 2026-11-30 |
| `bt.SetWeights` | `SetWeights(netuid, uids=None, weights=None, mechid=0, version_key=0, for_hotkey=None, raw_u16=False)`. Normalises and quantises weights, then picks plain `set_weights` or a **timelock (drand) commit** depending on the subnet's commit-reveal setting; the reveal is automatic. Preflights registration and rate limit. The chain also needs minimum stake plus a validator permit | installed pkg (inspect) | 2026-11-30 |
| Commit-reveal | Exists. `CommitWeights(..., commit_reveal_version=4)` forces timelock commit; `RevealWeights(netuid, uids, weights, salt, ...)` is the legacy salt flow. Hyperparams `commit_reveal_weights_enabled` (default **true**) and `commit_reveal_period` (default 1 tempo); both owner-settable | installed pkg (inspect) + llms-full.txt hyperparameter table + testnet netuid 1 | 2026-11-30 |
| Burn | No per-validator 'burn weights' call. Subnet-level emission split `[burn, recycle, owner, validator, miner]` is set by the owner (`set-subnet-emission-weights`); burn + recycle ≤ 0.33; rate-limited to once per 360 blocks. `recycle_or_burn` decides what happens to miner emission aimed at burn UIDs. For the spec §5.2 all-zero fallback, keep uniform weights over responsive miners; burn needs a design decision if wanted | llms-full.txt (emission weights section, errors table) | 2026-11-30 |
| Metagraph | `bt.metagraph.fetch(client, netuid, *, commitments=True) -> Metagraph | None` gives the typed object (`neurons: list[MetagraphNeuron]` with `uid, hotkey, validator_permit, axon, incentive, ...`). **Package vs docs:** `client.read('metagraph', netuid=...)` returns a raw **dict**, not a `Metagraph` | installed pkg (inspect) + testnet | 2026-11-30 |
| Registration / subnet | `RegisterSubnet(hotkey_ss58=None)`, `StartCall(netuid)` (owner-only, once, after a minimum delay), `BurnedRegister(netuid, hotkey_ss58=None)`, `PowRegister(...)` (owner must enable PoW), `SetHyperparameter(netuid, name, value)` (owner coldkey) | installed pkg (inspect) | 2026-11-30 |
| Testnet facts | Endpoint `bt.Subtensor('test')` reachable from the cloud session. Block time **12.0 s** (no fast blocks). `subnet_registration_cost` = **τ1.0** on 2026-11-30 (dynamic). Tempo: newest 25 subnets all **360 blocks = 72 min** (netuid 1 runs 99). Owner may set tempo 360–50,400, at most once per 360 blocks. A 45-min audit deadline fits in one default tempo. With commit-reveal period 1, weights apply about one tempo later | live testnet reads (`block_time`, `subnet_registration_cost`, `subnet_hyperparameters`) | 2026-11-30 |

## P0-T05 measurements (4 vCPU cloud container; Qwen2.5-0.5B-Instruct Q8_0; llama-cpp-python 0.3.38)
| Measure | Value | Source |
|---|---|---|
| One process, 4 threads, max_tokens 64 | 31.2 gen tok/s, 0.53 req/s, mean latency 1.9 s | results/2026-11-30_bench_cpu_mt64.json |
| One process, 4 threads, max_tokens 32 | 29.8 gen tok/s, 0.93 req/s | results/2026-11-30_bench_cpu_mt32.json |
| One process, 1 / 2 threads, max_tokens 32 | 0.31 / 0.55 req/s | results/2026-11-30_bench_cpu_mt32.json |
| 4 processes x 1 thread, max_tokens 32 (aggregate) | 0.27 req/s (worse than one 4-thread process) | results/2026-11-30_bench_cpu_mt32.json |
| Custom quant mix via `llama_model_quantize` + `tt_overrides` (C API in the wheel), FP16 → Q8_0 with 8 seeded tensor-group overrides to Q4_0/Q4_1/Q5_0/Q5_1 | build 6.0 s, 656 MB; greedy output differs from honest on 9/12 prompts | results/2026-11-30_substitute_check.json |
| Random LoRA (rank 8, attn_q + ffn_down, all 24 layers) written with `gguf`, loaded via `Llama(lora_path=...)` | build 0.03–0.10 s, 5.8 MB, load 0.7–1.2 s; greedy differs on 5/12 (b_std 0.002), 10/12 (0.01), 10/12 (0.05) | results/2026-11-30_substitute_check.json |
| Control: local FP16 → Q8_0 with no overrides vs the published Q8_0 | greedy differs on 0/12, so the quant-mix difference comes from the overrides alone (9/12 prompts, 40% word mismatch) | results/2026-11-30_quantmix_control.json |
| Honest, varied n_threads (1–4) / n_batch (8–512) / n_ubatch 16 | greedy differs on **0/12**; sampled at the same seed also 0/12 | results/2026-11-30_substitute_check.json, results/2026-11-30_serving_numerics.json |
| Honest with flash-attention on | greedy differs on 6/12 | results/2026-11-30_serving_numerics.json |
| Honest with flash-attention + q8_0 KV cache | greedy differs on 9/12 | results/2026-11-30_serving_numerics.json |

Testnet facts (block time, costs, tempos) are recorded in results/2026-11-30_testnet_reads.json (scripts/deploy/testnet_reads.py). The container has no cgroup CPU quota (4 vCPU, affinity 4); why 4 single-thread processes are slower than one 1-thread process is unexplained (Gate 0 review M5), so re-measure on the VPS before relying on it.

Notes: GitHub (llama.cpp release binaries) is blocked from the cloud session, but everything above uses pip packages only. On the 4 vCPU box, one multi-threaded process beats several single-thread ones. 8 vCPU numbers have **not** been measured; re-run `scripts/bench_cpu.py` on the VPS.

## Gate 0 reviewer findings (2026-11-30, fresh subagent, §6 checklist)
Checked and correct: the §5.3 example, the Option A/B budget arithmetic, config vs §9.
| ID | Severity | Finding | Status |
|---|---|---|---|
| C1 | critical | With honest greedy output byte-identical to a local copy, a miner can send temperature 0 and exact-match against its cache. That classifies honest vs substituted (and most evader/mixed decoys) with no statistical test. The skill doesn't transfer: real GPU providers never byte-match a CPU reference. FA-toggle gives only 2 configs to precompute | **owner decision**: proposed fix is the gateway enforcing temperature ≥ T_min and replacing client seeds with a secret per-request seed |
| C2 | critical | One quant mix + one LoRA per epoch is shared across all tokens and miners. Output fingerprints cluster tokens by variant, so colluders/sybils can share a fingerprint → label map, or pool samples (returns grow faster than linearly) | **owner decision**: proposed fix is per-(miner, task) secret LoRA (cheap) on top of shared quant mixes; sim test with a colluding pair |
| M1 | major | The commitment proves no change after the fact, not randomness. A validator can grind seeds (e.g. give a target an all-honest set), leak the schedule to its own miner, or show different hashes on its own JSON page | **owner decision**: commit the seed first and derive labels from PRF(seed, future block hash / drand round); anchor H on-chain via commitments now rather than as a stretch goal |
| M2 | major | N unbounded (hotkey registration τ0.0005 on testnet): load scales with N·K·B | **owner decision**: audit a random subset of ≤ N_max miners per epoch, or scale B with N |
| M3 | major | Budget caps request count, not prompt length; long prompts can slow the shared farm and push rivals past the deadline | fix in Phase 1: cap prompt tokens, per-miner fair queuing, benchmark long prompts |
| M4 | major | Real endpoints are distinguishable (GPU latency, never byte-match) and unscored, so product verdicts are weakly incentivised | document in pitch; normalise/pad real-endpoint responses like decoys |
| M5 | major | Parallel benchmark result untrustworthy (single short runs, unexplained slowdown) | no cgroup quota found; re-run with repeats on the VPS |
| M6 | major | Quant-mix result lacked a no-override control | **fixed**: control shows 0/12 differences without overrides |
| m1 | minor | D2 clip edge: when π̂ ∈ {0,1}, a constant 0.02/0.98 beats the baseline | fix in P1-T02: LL₀ = loss of the constant clip(π̂) |
| m2 | minor | max(0, EMA) is convex near 0, so variance helps weak miners slightly; estimated negligible | document; check in the D3 sim test |
| m3 | minor | Per-epoch skill sd ≈ 0.25 at K=8; EMA sd ≈ 0.08 | report confidence intervals in sim and live results |
| m4 | minor | Re-registering resets a negative EMA to 0 | document (registration cost is the deterrent) |
| m5 | minor | `netuid` defaulted to 0 (root) | **fixed**: now `None` |
| m6 | minor | Config test skipped some fields | **fixed** |
| m7 | minor | §2.1 still claims serving variation prevents byte-identical outputs | update after the C1 decision |
| m8 | minor | Testnet numbers had no file in results/ | **fixed**: results/2026-11-30_testnet_reads.json; LoRA build time corrected to 0.03–0.10 s |
| m9 | minor | Unspecified: decoy error handling, late verdicts after reveal, canonical schedule_json | specify in P1-T01/T10 |

## Waiting on Ronnie
Order matters: test TAO can take days, and it needs a wallet address, which needs a machine with btcli. Wallets live on the VPS only (docs/03), so **rent the VPS early**.

- [ ] **1. Rent a CPU VPS now (not Dec 15).** Ubuntu 24.04, x86-64, **8 dedicated vCPU** (not shared/burstable), 16 GB RAM, 40 GB disk, public IPv4. Dedicated cores matter: the decoy budget is sized from measured CPU throughput (results/2026-11-30_bench_cpu_*.json, measured on 4 vCPU).
- [ ] **2. On the VPS, install and create the owner wallet** (testnet only; never reuse a mainnet key):
  ```bash
  sudo apt-get update && sudo apt-get install -y git curl
  curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.local/bin/env
  git clone https://github.com/ronniethedevv/litmus.git && cd litmus
  bash scripts/setup_cloud.sh && source .venv/bin/activate
  uv pip install -e '.[chain]'
  btcli wallet create -w litmus-owner -H default
  btcli wallet show -w litmus-owner -n test
  ```
  Write the mnemonic down offline. Copy the coldkey address (starts with 5…) from `wallet show`.
- [ ] **3. Request test TAO on the Bittensor Discord** (testnet faucet / help channel; btcli v11 has no faucet command). Ask for **10 test TAO** to the coldkey address. Why 10: subnet creation was τ1.0 on 2026-11-30 (`btcli subnets create-cost -n test`) and doubles after each new subnet before decaying; hotkey registration was τ0.0005 on netuid 1; the validator also needs stake for a permit.
- [ ] **4. Check costs** when the TAO arrives, and paste me the output:
  ```bash
  btcli subnets create-cost -n test
  btcli wallet balance -w litmus-owner -n test
  ```
- [ ] **5. Optional:** allow `arxiv.org` and `www.dragos.com` in the cloud environment's network settings, so citations can be checked against the primary text. Otherwise check arXiv 2604.08407's router figures (9 / 17 / 1) yourself before the pitch.
- [ ] **6. Optional, Phase 4:** OpenRouter API key with a small budget for real-endpoint audits.

## Open questions
- ~~D1 serving variation~~ resolved by D9.
- *(old)* **D1 serving variation doesn't work as specified.** Varying threads, batch and micro-batch leaves honest outputs byte-identical to a miner's local copy (0/12 differ), even when sampling with the same seed. Proposal: (a) the gateway replaces any client `seed` with a secret per-request seed, so sampled outputs can't be replayed; (b) honest decoys toggle flash-attention per epoch (same maths, different float order; greedy differs on 6/12), which mimics the numeric noise of real providers on other hardware. Don't use a q8_0 KV cache for honest decoys: it quantizes state, so it's closer to a cheap substitution. Consequence: honest numeric noise is about as large as a weak LoRA (b_std 0.002 → 5/12), so perturbed-substitute strength has to be calibrated in the Phase 1 sim so that it is detectable by a statistical test but not by exact match.
- *(adopted in D10)* **Cheapest secret substitutes (D1 proposal).** `perturbed`: a random rank-8 LoRA built per epoch with `gguf` (0.03–0.10 s, 5.8 MB, applied at load over the public Q8_0). `quantized`: a per-epoch quant mix from FP16 through the wheel's `llama_model_quantize` with seeded `tt_overrides` (~6 s, 656 MB). Together that is well under a minute per epoch, with no compile and no GitHub. The validator needs the FP16 file (`fetch_models.sh --with-fp16`). LoRA scale and quant-mix rules are tuned in the Phase 1 sim.
- *(adopted as D13, Option A)* **Compute budget (D4 proposal).** Measured 0.93 req/s at max_tokens 32 on 4 vCPU (one 4-thread process). Worst-case decoy requests per epoch = N·K·B.
  - **Option A (recommended start):** keep tempo 360 (72 min), deadline 45 min, N = 5, K = 8, B = 30, max_tokens = 32 → 1,200 requests ≈ 21.5 min = **48%** of the deadline on 4 vCPU. Evader burst threshold becomes the floor (4 per 60 s).
  - **Option B (if MMD power at B = 30 is too low):** owner sets tempo 720 (144 min), deadline 100 min, K = 8, B = 60, max_tokens = 32 → 2,400 requests ≈ 43 min = **43%**. Fewer epochs per 72 h testnet run (about 30 instead of 60).
  - P1-T07 measures detection power at B = 30 vs 60 before we choose. An 8 vCPU VPS should add headroom, but that's unmeasured.
- Burn fallback: v11 has no per-validator burn weights, only the owner-set subnet emission split (burn + recycle ≤ 33%). Keep the §5.2 all-zero fallback as uniform weights over responsive miners? (Recommended: yes.)
- `other_family` substitute (D1) is built from a public file, so a miner could fingerprint it directly. Keep it optional, serve it with a secret perturbation too, or drop it? Decide after the Phase 1 sim.

## Backlog (not now)
- Build the evader benchmark-prompt hash list (D5 sources) and check it in the P1-T09 sim (`benchmark_hashes_path`); the detector supports it already.
- Re-measure latency masking on the VPS with more requests per condition.
- Hosting decoys at varied addresses (production indistinguishability)
- Anchoring commitments on-chain
- Weighted-score wagering payouts (Lambert et al.)
- Canary-leak and tool-tamper mechanism
