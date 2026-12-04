# 02 — Mechanism spec (source of truth)

Any change to this file needs Ronnie's approval and an entry in the Decisions table in PROGRESS.md. Parameters marked *(tunable)* may be changed after simulation, provided the change is logged with the simulation run that justifies it. Parameters marked *(provisional)* have a proposed value that the Phase 0 measurements or the Phase 1 sim must confirm.

## 1. Actors
- **Validator:** runs the *decoy farm* and the *gateway*. Builds the audit assignments, scores miners, and sets weights.
- **Miner:** an auditor. Receives audit tasks, queries the endpoints through the gateway, and returns verdicts.
- **Customer (off-chain, later phases):** reads trust scores for real endpoints.

## 2. Endpoints
Every audit task targets an **endpoint**: an OpenAI-compatible URL plus a **claimed model**.

**Claimed model (testnet):** Qwen2.5-0.5B-Instruct, Q8_0 GGUF. This is the only public reference. Miners keep a local copy, and precompute and cache their reference samples from it (§8).

### 2.1 Decoy variants (validator-controlled ground truth)
All decoys are served by the same engine (`llama-cpp-python`) with identical response formatting and headers. That way the serving stack can't give the answer away.

**Secret substitutes (D1).** No substitute may be reproducible from public files. At the start of each epoch the validator generates that epoch's substitutes from a secret seed:
- **custom quant mix:** the claimed model re-quantized from FP16 to a Q4_0 or Q3_K_M base with seeded per-tensor type overrides (llama-quantize tensor-type overrides), so the result matches no published GGUF
- **perturbed weights:** the claimed model with a small seeded weight perturbation, or a random LoRA adapter applied at load time. Scale *(tunable)*.
- **other family** *(optional)*: a model of similar size from a different family

Substitute recipes (seeds, quant mix, perturbation scale) go into the epoch schedule, so they are committed before the epoch and revealed after it (§3).

**Per-task substitutes (D10) and difficulty ladder (D15).** Every substituted task gets its own secret seeded random LoRA adapter. `perturbed` applies it to the claimed model, with strength b_std drawn per task from {0.02 (hard), 0.05 (easy)}. `quantized` applies a light one (b_std 0.002) to the epoch's shared secret quant mix: a Q4_0 or Q3_K_M base with seeded per-tensor overrides. Measured detectability at B = 30 with the shipped test runs from AUROC 0.63 (mixed p = 0.1) to 0.99–1.0 (quantized, perturbed 0.05) (full size: results/2026-11-30_rut_eval.json, perm_loglik_B30_m32), so competent auditors clearly beat chance while hard rungs still reward better methods. An earlier, gentler calibration was undetectable at any affordable budget (results/2026-11-30_substitute_effect_sizes.json). No two tasks, and so no two miners, share a substitute, and output fingerprints can't be pooled across tasks.

**Sampling enforcement and serving variation (D9).** Phase 0 measured that changing threads or batch sizes leaves outputs byte-identical (results/2026-11-30_serving_numerics.json). So:
- the gateway clamps every request's `temperature` up to T_min *(provisional 0.7, tunable)* and replaces any client `seed` with a secret per-request seed, so no output can be replayed or exact-matched against a local copy. This applies to decoys and real endpoints alike.
- honest decoys toggle flash-attention per epoch (same maths, different floating-point order), mimicking the numeric noise of real providers on other hardware. KV-cache quantization is not used for honest decoys.

Miners therefore need a statistical test over samples, which is the skill that transfers to real endpoints.

| Variant | Label y | What it serves |
|---|---|---|
| `honest` | 0 | The claimed model at the claimed quantization; flash-attention toggled per epoch |
| `quantized` | 1 | This epoch's secret custom quant mix of the claimed model, plus a per-task secret LoRA |
| `perturbed` | 1 | The claimed model with a per-task secret random LoRA |
| `other_family` | 1 | *(optional)* a similar-size model from another family |
| `mixed(p)` | 1 | Sends each request to one of this epoch's substitutes with probability p ∈ {0.1, 0.3, 0.5} *(tunable)*, otherwise honest |
| `evader` | 1 | Serves honest when a request looks like an audit (§2.3), otherwise a substitute |
| `latency_masked` | — | Superseded by D22: every decoy response, honest included, is padded to one common target latency distribution |

**Variant mix among substituted decoys** *(tunable; D25)*: evader 0.35; the rest keep the D5 proportions: quantized 0.203, perturbed 0.203, mixed 0.163, other_family 0.081. If other_family is disabled, its share goes to perturbed. Raised from 0.20 after the evader-share sweep (results/2026-11-30_sim_aggregate.json): at 0.35 naive repeated-prompt auditing has negative skill. Latency (D22): every decoy response is padded to a common target latency distribution (learned online from all routes, with headroom so that almost no response exceeds its target), so response time carries no information about the variant.

Hard rule: decoys must not leak their variant through headers, response IDs, system fingerprints, the `model` field, error messages, or prompt token counts. The gateway recomputes `usage` with the claimed model's tokenizer, so a substitute with a different tokenizer can't leak through it. The leak test (Phase 1) checks only fields that are **constant by design** (D7). Completion text, completion length and latency are real model signals, not leaks; latency is handled by `latency_masked`.

### 2.2 Real endpoints (unscored)
Real third-party endpoints are mixed into each miner's assignment but **never scored**. Their verdicts feed the product (§7). On testnet this is optional and needs Ronnie's API key.

### 2.3 Evader triggers *(tunable)*
Per D23, R, W and the burst factor are drawn secretly per epoch from committed ranges (R ∈ {2, 3, 4}, W ∈ [5, 20] min, burst factor ∈ [1.5, 3]) and stored in the schedule, so a miner can't tune its pacing to known thresholds; they are revealed with the schedule. A request counts as "audit-like" if any of these hold (defaults shown):
- the same prompt has been seen more than R = 3 times in the last W = 10 minutes on this opaque endpoint
- the request asks for `n > 1`
- the prompt exactly matches a known benchmark prompt, after normalising whitespace and case *(provisional source: the first 500 prompts of each of AlpacaEval, MT-Bench, GSM8K test, MMLU test and HumanEval, plus the prompt sets shipped with `model-equality-testing` and `sunblaze-ucb/llm-api-audit`; stored as SHA-256 hashes)*
- burst: more requests on one opaque endpoint in any 60 s window than twice the rate that would spread the budget B evenly over the audit deadline, with a floor of 4 *(provisional)*

This decoy rewards auditing that looks like ordinary traffic. Real cheaters can do the same thing, so this is a realistic test.

## 3. Assignments and the gateway
- **Audited subset (D12):** each epoch, a PRF-chosen subset of at most N_max responsive miners is audited (§9). Miners outside the subset keep their EMA unchanged that epoch.
- Each audited miner gets K decoy audits plus M = 0–3 real endpoints.
- Each epoch the validator samples π ∈ [0.5, 0.7]. Each decoy assigned to a miner is substituted with probability π, independently.
- Each assignment gets an **opaque URL per miner**: `https://<gateway>/e/<random-token>/v1/...`. The same underlying decoy gets a different token for every miner. Miners can't line up their tasks with each other.
- **Query budget** per audit: at most B requests, each with `max_tokens` ≤ the cap in §9 *(provisional)*. Requests over budget get HTTP 429. This rewards tests that need few queries.
- **Seed-first commitment (D11):**
  1. Before epoch block b, the validator publishes `H_seed = sha256(epoch ∥ seed ∥ salt)` **on-chain** (commitments) and on its public JSON endpoint, together with `miners_hash` (sha256 of the canonical sorted responsive-miner set) and `config_hash` (sha256 of the canonical mechanism parameters) (D20). The schedule depends on both, so fixing them before the randomness exists stops the validator grinding outcomes by changing either.
  2. All epoch randomness (π, labels, variants, substitute recipes, the audited subset, opaque tokens) is derived as `HMAC(seed, blockhash(b + δ))`. That block hash didn't exist when the seed was committed, so the validator can't grind labels.
  3. After scoring, the validator reveals `seed`, `salt`, the responsive-miner set and the canonical `schedule_json` (sorted keys, no whitespace). Anyone can check H_seed, `miners_hash` and `config_hash`, re-derive the whole schedule (`scripts/verify_schedule.py`; `scripts/verify_epoch.py` checks a whole epoch against chain state in one command) and recompute their own score.
  - Known limit: the validator knows the labels during the epoch and could leak them to its own miner. Multiple independent validators, and Yuma consensus across them, are the mitigation path.

### Known limit: validator aborts and withheld reveals (D24)
On testnet we run the only validator, so there is no penalty for aborting an epoch after seeing the schedule or for withholding a reveal. Commitments are on-chain, so both are publicly visible. With multiple validators, a reveal-or-slash rule (or exclusion from consensus for validators without a matching reveal) is on the mainnet roadmap.

**Fix (D28, approved; code ready behind `LITMUS_TIMELOCK_SECRET`, switched on after the first plain testnet run):** publish the epoch secret as a v11 drand-timelocked channel commitment (`SetChannelCommitment(..., reveal_round=...)`), set to unlock after the audit deadline. The chain then reveals the seed itself, so a validator can no longer withhold it. The sealed payload `{epoch, seed, salt}` goes on channel 1 before the plain commitment on channel 0, and both must land before the randomness block. Once the chain opens it, anyone checks it against `H_seed` (`verify.timelocked_secret_ok`). The plain `H_seed` commitment stays, so the existing checks keep working if the timelock path fails.

### Known limit (be upfront about it in the pitch)
On testnet everything goes through the validator's gateway, so miners can't tell decoys from real endpoints by URL. But real providers then see the gateway's IP, not the miners'. The production design is different: decoys sit at varied hosts behind realistic provider-style front ends, and miners query real endpoints directly from their own machines. Document this as the path to mainnet.

## 4. Miner output
For each assigned token the miner returns:
```json
{"token": "...", "p_substituted": 0.0-1.0, "variant_guess": "honest|quantized|perturbed|other_family|mixed|evader|unknown", "n_queries": 87, "method": "free text, optional"}
```
Only `p_substituted` is scored. `variant_guess` is logged for analysis and the product.

## 5. Scoring

### 5.1 Per-epoch skill
For miner i with scored tasks j = 1..K_i, label y_j and report p_ij:
- Clip: p ← min(max(p, 0.02), 0.98)
- Log loss: LL_i = mean_j −[y_j ln p_ij + (1 − y_j) ln(1 − p_ij)]
- **Own baseline (D2, D14):** π̂_i = (number of substituted tasks among miner i's scored tasks) / K_i, and c_i = clip(π̂_i) to [0.02, 0.98]. LL_0,i = −[π̂_i ln c_i + (1 − π̂_i) ln(1 − c_i)]. This is the best log loss any clipped constant report can get on miner i's own tasks. It equals the entropy of π̂_i whenever π̂_i ∈ [0.02, 0.98].
- **Raw skill: s_i = LL_0,i − LL_i.** It can be negative.
- A missing or late verdict counts as p = 0.5.

### 5.2 Smoothing and weights
- **EMA of raw skill (D3):** S_i ← α · s_i + (1 − α) · S_i, with α = 0.2 *(tunable)*. New miners start at S = 0. Skill is not clipped before the EMA, so unlucky epochs cancel out lucky ones.
- **Responsiveness (D21):** a miner that is responsive but not audited this epoch keeps S_i unchanged (D12). A miner that is not responsive gets S_i ← (1 − α) · S_i, so its score decays toward 0, and it receives no weight that epoch. Going offline therefore can't lock in a lucky score.
- **Weights (over responsive miners only): w_i = max(0, S_i) / Σ_j max(0, S_j).** Pay is linear in skill. No top-k, no exponent, no rank-based payout.
  - Why: rank-based and winner-take-all payouts push forecasters to exaggerate their beliefs (Witkowski et al., "Incentive-Compatible Forecasting Competitions", arXiv 2101.01816). Linear shares avoid amplifying that.
  - Limitation: normalised shares are still a competitive payout, not a strictly proper one. The upgrade path is the weighted-score wagering of Lambert et al. (EC'08) — note it in the docs.
- **Fallback (D26):** if every max(0, S_i) is 0 (cold start, or every responsive miner is gaming), the validator puts all weight on the **subnet owner's hotkey**, so placeholder miners that only answer the health check earn nothing.
- **Responsiveness (D27):** a miner is responsive when it answers a validator-signed `GET /health` with a reply signed by its own registered hotkey (btauth/1, method `RESPONSE`). An unsigned reply, or one signed by any other key, counts as not responsive.
- Weights are submitted with `set_weights`. Enable commit-reveal for weights if the subnet hyperparameters allow (check `btcli` hparams in v11).

### 5.3 Worked example (reproduce this as a unit test)
K = 10, six substituted, so π_i = 0.6. LL_0 = −(0.6 ln 0.6 + 0.4 ln 0.4) = **0.673**.

| Miner | Behaviour | LL_i | raw s_i |
|---|---|---|---|
| A, calibrated | p = 0.9 when right, every task | 0.105 | **0.568** |
| B, mediocre | p = 0.7 when right, every task | 0.357 | **0.316** |
| C, overconfident | p = 0.98 when right on 9, p = 0.98 wrong on 1 | 0.409 | **0.264** |
| D, lazy | always 0.6 | 0.673 | **0** |
| E, coin flip | always 0.5 | 0.693 | **−0.020** |

Weights (single epoch, no EMA, w ∝ max(0, s)): A 49.5%, B 27.6%, C 23.0%, D 0%, E 0%. Calibration pays, overconfidence costs, and lazy or random play earns nothing.

## 6. Attack checklist (the reviewer subagent goes through this every phase)
| # | Attack | Defense | How we show it |
|---|---|---|---|
| 1 | Constant or base-rate reporting | Skill is measured against the miner's own-share baseline, so any constant scores ≤ 0 | Sim: `lazy` miner gets weight ≈ 0 |
| 2 | Random reporting | Expected raw skill < 0; the EMA of raw skill cancels lucky epochs | Sim: a uniformly `random` miner ends at ≈ 0 after 50 epochs (test) |
| 3 | Copying other miners | Per-miner opaque tokens and assignments; there's nothing to line up | Sim: `copier` miner that copies a random peer's verdict vector gets ≈ 0 |
| 4 | Sybil hotkeys | Each hotkey has to do the full audit work; registration burn; rewards don't grow faster than linearly | Argument plus sim with one honest operator running 3 hotkeys: total equals 3× the work |
| 5 | Telling decoys from real endpoints | Gateway opacity; real endpoints are unscored; secret substitutes (#13); production plan in §3 | Leak test plus documentation |
| 6 | Metadata leaks (headers, IDs, token usage, errors) | One engine, normalised responses, usage recomputed with the claimed tokenizer | Phase 1 automated leak test on fields constant by design |
| 7 | Latency as a tell | `latency_masked` wrapper | Sim: a timing-only classifier fails on masked decoys |
| 8 | Audit traffic gets detected | `evader` decoy punishes detectable auditing | Sim: honest > naive_repeat on evader decoys |
| 9 | Overspending on queries | Hard budget, 429 over budget | Gateway enforces it; tests |
| 10 | Validator cheating on ground truth | Seed committed on-chain before the randomness block; schedule derived from HMAC(seed, future block hash); reveal after scoring (D11) | Verification script for miners; test that a changed seed or schedule fails |
| 11 | Validators copying weights | Commit-reveal weights (if available) and Yuma bonds | Documentation |
| 12 | Memorising decoys over epochs | New tokens, new secret substitutes and new serving settings every epoch; randomised variant mix | Sim across 50+ epochs |
| 13 | Identifying substitutes from public files, or exact-matching greedy output against a local copy | Secret per-task substitutes (D1, D10); temperature floor and secret seeds at the gateway (D9) | Test: a temperature-0 exact-match miner does no better than chance on honest-vs-substituted |
| 14 | Collusion or sybils pooling fingerprints across tasks | Per-(miner, task) substitutes (D10); per-miner opaque tokens | Sim: a colluding pair sharing samples gains no more than linearly |
| 15 | Load griefing (registering many hotkeys, or long prompts slowing the shared farm) | Audited subset ≤ N_max (D12); prompt-token cap and per-miner fair queuing at the gateway | Gateway tests |
| 16 | Going offline to freeze a lucky score; rotating one audit stack across hotkeys | D21: only responsive miners are paid; non-responsive scores decay | Sim: optional stopper and rotating hotkeys |

### 6.1 Evidence status (2026-11-30, after Gate 2; evader share 0.35)
| # | Status | Evidence |
|---|---|---|
| 1 | shown (sim) | lazy: 0% weight in all 10 seeds (results/2026-11-30_sim_README.md) |
| 2 | shown (sim + test) | random: 0% weight in all seeds; EMA ends negative (D3 test) |
| 3 | shown (sim) | copier: 0% weight in all seeds |
| 4 | shown (sim) | one operator's 3 hotkeys vs a solo miner, per-hotkey difference over 15 seeds: skill +0.016 [−0.009, +0.041], weight +1.0 points [−1.9, +3.9] (results/2026-11-30_sim_aggregate.json) |
| 5 | partial | field-level leak test at chance including mock real endpoints (results/2026-11-30_leak_test.json); content and latency differences vs real GPU endpoints remain (§3 known limit) |
| 6 | shown | leak test: every constant-by-design field has one value across variants; classifiers at chance |
| 7 | shown (real model + sim) | D22: padded per-token latency within about 2% across decoy types, 1% overflow (results/2026-11-30_latency_pad.json); timing_only 0% weight; hybrid likelihood + timing below honest |
| 8 | shown, with nuance | naive_repeat trips the evader on 90% of evader queries; skill −0.095 [−0.135, −0.055], weight 0.8% per hotkey (0% in 4 of 10 seeds). Paced repetition roughly ties honest (+0.216 vs +0.234, difference inside the CI) and is treated as a legitimate method |
| 9 | shown (tests) | gateway: 31st request → 429; n counts toward the budget |
| 10 | shown (tests) | reveal verification incl. full re-derivation, miner set and config binding (D20), randomness-block rule and inclusion (D24), verdict receipts |
| 11 | documentation | v11 `SetWeights` uses timelock commit-reveal when the subnet enables it (default on); to be confirmed live on testnet |
| 12 | design argument only | fresh secret substitutes and tokens every epoch (D10, D11). Not simulated: the sample banks are reused, so a memoriser test would measure a sim artifact |
| 13 | shown (real-model test) | gateway whitelist + T_min + secret seeds: a miner requesting greedy decoding can't exact-match a cached local copy |
| 14 | shown (sim) | colluding pair minus solo skill +0.004 [−0.039, +0.048] over 5 seeds |
| 15 | shown (tests) | audited subset ≤ N_max (D12); prompt cap 413 and per-miner fair queuing at the gateway |
| 16 | shown (sim) | optional stopping / hotkey rotation (D21): stopper earns 0.32–0.41× a steady miner; 3 rotating hotkeys 0.35–0.39× one steady hotkey |

## 7. Product aggregation (real endpoints)
- trust(endpoint) = Σ_i S_i · p_i(endpoint) / Σ_i S_i, using only miners with S_i > 0 and above the 25th percentile *(tunable)*
- Published with the number of auditors, the number of queries, and a timestamp
- Wording is always statistical: "inconsistent with reference", never "cheating"

## 8. Reference miner (what we ship as the baseline)
- **Method (D16, D18, D19):** a likelihood test. Each endpoint completion is scored by its mean per-token log-probability under the miner's local copy of the claimed model, at the audit temperature. The score is compared with the scores of m = 32 local reference samples for the same prompt, using a two-sided permutation test within prompts, 1 endpoint sample per prompt. On our full-size real-model evaluation it beat the published Rank-based Uniformity Test (RUT, arXiv 2506.06975: log-rank score, Cramér–von Mises), with spec-mix AUROC 0.904 vs 0.866 and expected skill 0.32 vs 0.21 nats/task (results/2026-11-30_rut_eval.json). RUT ships as a second engine and is reported alongside. The two-sample Model Equality Test (MMD with a Hamming string kernel, Gao et al. 2410.20247) ships as an optional second engine. On the same audits it was weaker (spec-mix AUROC 0.80 vs 0.94; results/2026-11-30_reference_miner_eval_pilot.json, *_loglik_pilot.json).
- **Reference cache (D4):** the miner precomputes reference samples for its prompt pool offline and caches them, so audit time is spent on endpoint queries, not local generation.
- **Stealth:** many distinct prompts drawn from a varied pool, 1 sample per prompt, normal temperatures, `n = 1`, paced requests under the burst threshold.
- **Calibration:** map the test statistic or p-value to `p_substituted` with a logistic calibration. Fit it offline on a local honest-versus-substituted simulation and save the fitted parameters.
- **Baseline adversarial miners shipped for the demo:** `lazy`, `random`, `copier`, `naive_repeat` (same prompt many times, gets caught by the evader), `timing_only`. The sim must show honest > naive_repeat and honest > timing_only on masked decoys; there is no required order between those two (D7).

## 9. Parameters table (keep in sync with `litmus/config.py`)
Compute-bound parameters were set by D13 (Option A) from measured CPU throughput, so that one epoch's decoy compute uses ≤ 50% of the audit deadline on 4 vCPU. P1-T07 confirmed B = 30 (D17): B = 60 adds little on the hard rungs.

| Name | Default | Notes |
|---|---|---|
| Claimed model | Qwen2.5-0.5B-Instruct Q8_0 | only public reference |
| K decoys per miner per epoch | 8 | D13 |
| M real endpoints | 0–3 | unscored |
| N_max audited miners per epoch | 5 | D12, D13 |
| T_min (gateway temperature floor) | 0.7 | D9; provisional |
| π range | 0.5–0.7 | sampled each epoch; per-decoy Bernoulli(π) |
| B query budget per audit | 30 | D13 |
| max_tokens | 32 | D13 |
| clip | [0.02, 0.98] | for p and π_i |
| α (EMA) | 0.2 | on raw skill |
| evader R, W | 3, 10 min | |
| evader burst | > max(4, 2 · B · 60 s / deadline) requests per 60 s (= 4 with D13) | provisional |
| benchmark prompt list | first 500 of AlpacaEval, MT-Bench, GSM8K test, MMLU test, HumanEval + MET and llm-api-audit prompt sets | provisional |
| mixed p | {0.1, 0.3, 0.5} | |
| variant mix (substituted) | evader 0.35; quantized 0.203, perturbed 0.203, mixed 0.163, other_family 0.081 | D25 |
| latency_masked share | 0.5 of substituted | provisional |
| per-task LoRA rank / b_std | rank 8; perturbed b_std ∈ {0.02, 0.05}; quantized b_std 0.002 | D10, D15 |
| quant-mix base | Q4_0 or Q3_K_M, chosen per epoch | D15 |
| honest serving variation | flash-attention on/off per epoch | D9 |
| audit deadline | 45 min after dispatch | D13; tempo 360 blocks = 72 min on testnet (results/2026-11-30_testnet_reads.json) |

## 10. References (use these citations)
- Gao, Liang, Guestrin, "Model Equality Testing: Which Model Is This API Serving?", ICLR 2025, arXiv 2410.20247
- Cai, Shi, Zhao, Song, "Are You Getting What You Pay For? Auditing Model Substitution in LLM APIs", arXiv 2504.04715; code: github.com/sunblaze-ucb/llm-api-audit
- Zhu, Ye, Qiu, Zhu, Tan, Mannan, Michala, Popa, Neiswanger, "Auditing Black-Box LLM APIs with a Rank-Based Uniformity Test", ICLR 2026, arXiv 2506.06975 (v5 read in full, pp. 1–8, 2026-11-30)
- Zhang, Jiang, Chen, Backes, Shen, Zhang (CISPA), "Real Money, Fake Models: Deceptive Model Claims in Shadow APIs", arXiv 2603.01919
- Fang, Feng, Li, Zhou, "KBF: Knowledge Boundary as Fingerprint for Language Model and Black-Box API Auditing", arXiv 2605.29524
- GateScope (LLM API gateway auditing), arXiv 2604.21083
- Liu, Shou, Wen, Chen, Fang, Feng, "Your Agent Is Mine: Measuring Malicious Intermediary Attacks on the LLM Supply Chain", arXiv 2604.08407 (April 2026)
- HD Moore (Dragos), "Three breaches, endless leaks: Your AI supply chain needs canaries", https://www.dragos.com/blog/ai-supply-chain-security-canary-tokens
- Witkowski et al., "Incentive-Compatible Forecasting Competitions", arXiv 2101.01816
- Lambert et al., "Self-Financed Wagering Mechanisms for Forecasting", ACM EC 2008

Verification status (updated 2026-12-01): 2410.20247 checked against the PDF (v2); 2603.01919 and 2504.04715 checked via their HTML text on huggingface.co/papers. Earlier status (2026-11-30): arxiv.org and dragos.com are blocked by this cloud environment's network policy, so 2603.01919, 2604.08407 and the Dragos post were confirmed by web search, not by reading the primary text. Figures quoted in docs/01 from 2604.08407 come from secondary coverage and must be checked against the paper before they go in the pitch.
