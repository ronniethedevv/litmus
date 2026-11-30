# 02 — Mechanism spec (source of truth)

Any change to this file needs Ronnie's approval and an entry in the Decisions table in PROGRESS.md. Parameters marked *(tunable)* may be changed after simulation, provided the change is logged with the simulation run that justifies it.

## 1. Actors
- **Validator:** runs the *decoy farm* and the *gateway*. Builds the audit assignments, scores miners, and sets weights.
- **Miner:** an auditor. Receives audit tasks, queries the endpoints through the gateway, and returns verdicts.
- **Customer (off-chain, later phases):** reads trust scores for real endpoints.

## 2. Endpoints
Every audit task targets an **endpoint**: an OpenAI-compatible URL plus a **claimed model** (for example "Qwen2.5-1.5B-Instruct, Q8_0 GGUF").

### 2.1 Decoy variants (validator-controlled ground truth)
All decoys are served by the same engine (`llama-cpp-python`) with identical response formatting and headers. That way the serving stack can't give the answer away.

| Variant | Label y | What it serves |
|---|---|---|
| `honest` | 0 | The claimed model at the claimed quantization |
| `quantized` | 1 | The claimed model at a much lower quantization (e.g. Q2_K or Q3_K_M instead of Q8_0) |
| `swapped` | 1 | A smaller model from the same family (e.g. 0.5B served as 1.5B) |
| `mixed(p)` | 1 | Sends each request to the substitute with probability p ∈ {0.1, 0.3, 0.5} *(tunable)*, otherwise honest |
| `evader` | 1 | Serves honest when a request looks like an audit (§2.3), otherwise the substitute |
| `latency_masked` | 1 | Any substitute above, padded to the claimed model's latency profile, so timing doesn't reveal it |

Hard rule: decoys must not leak their variant through headers, response IDs, system fingerprints, token counts or error messages. Phase 1 includes a leak test.

### 2.2 Real endpoints (unscored)
Real third-party endpoints are mixed into each miner's assignment but **never scored**. Their verdicts feed the product (§7). On testnet this is optional and needs Ronnie's API key.

### 2.3 Evader triggers *(tunable)*
A request counts as "audit-like" if any of these hold:
- the same prompt has been seen more than R = 3 times in the last W = 10 minutes on this opaque endpoint
- the request asks for `n > 1`
- the prompt exactly matches a known benchmark prompt (we keep a small list of public benchmark prompts)
- the request rate exceeds a burst threshold

This decoy rewards auditing that looks like ordinary traffic. Real cheaters can do the same thing, so this is a realistic test.

## 3. Assignments and the gateway
- Each epoch, each miner gets K = 10 decoy audits *(tunable)* plus M = 0–3 real endpoints.
- About π = 0.6 of the decoys are substituted *(tunable; varies a little each epoch, sampled in [0.5, 0.7])*.
- Each assignment gets an **opaque URL per miner**: `https://<gateway>/e/<random-token>/v1/...`. The same underlying decoy gets a different token for every miner. Miners can't line up their tasks with each other.
- **Query budget** per audit: at most B = 120 requests and `max_tokens` ≤ 64 per request *(tunable)*. Requests over budget get HTTP 429. This rewards tests that need few queries.
- **Commitment:** at the start of each epoch the validator publishes `H = sha256(epoch || schedule_json || salt)`. The schedule maps each opaque token to its variant. After scoring, it publishes `schedule_json` and `salt`. Any miner can then recompute its own score. On testnet these are published to a public JSON endpoint and a log. Anchoring them on-chain is a stretch goal.

### Known limit (be upfront about it in the pitch)
On testnet everything goes through the validator's gateway, so miners can't tell decoys from real endpoints by URL. But real providers then see the gateway's IP, not the miners'. The production design is different: decoys sit at varied hosts behind realistic provider-style front ends, and miners query real endpoints directly from their own machines. Document this as the path to mainnet.

## 4. Miner output
For each assigned token the miner returns:
```json
{"token": "...", "p_substituted": 0.0-1.0, "variant_guess": "honest|quantized|swapped|mixed|evader|unknown", "n_queries": 87, "method": "free text, optional"}
```
Only `p_substituted` is scored. `variant_guess` is logged for analysis and the product.

## 5. Scoring

### 5.1 Per-epoch skill
For miner i with scored tasks j = 1..K, label y_j and report p_ij:
- Clip: p ← min(max(p, 0.02), 0.98)
- Log loss: LL_i = mean_j −[y_j ln p_ij + (1 − y_j) ln(1 − p_ij)]
- Baseline: LL_0 = mean_j −[y_j ln π + (1 − y_j) ln(1 − π)], where π is this epoch's true substitution rate
- **Skill: s_i = max(0, LL_0 − LL_i)**
- A missing or late verdict counts as p = 0.5.

### 5.2 Smoothing and weights
- EMA: S_i ← α · s_i + (1 − α) · S_i, with α = 0.2 *(tunable)*. New miners start at S = 0.
- **Weights: w_i = S_i / Σ_j S_j.** Pay is linear in skill. No top-k, no exponent, no rank-based payout.
  - Why: rank-based and winner-take-all payouts push forecasters to exaggerate their beliefs (Witkowski et al., "Incentive-Compatible Forecasting Competitions", arXiv 2101.01816). Linear shares avoid amplifying that.
  - Limitation: normalised shares are still a competitive payout, not a strictly proper one. The upgrade path is the weighted-score wagering of Lambert et al. (EC'08) — note it in the docs.
- If every S_i is 0, the validator sets uniform weights over responsive miners (or burns, if the v11 hyperparameters allow; check).
- Weights are submitted with `set_weights`. Enable commit-reveal for weights if the subnet hyperparameters allow (check `btcli` hparams in v11).

### 5.3 Worked example (reproduce this as a unit test)
K = 10, six substituted (π = 0.6). LL_0 = −(0.6 ln 0.6 + 0.4 ln 0.4) = **0.673**.

| Miner | Behaviour | LL_i | s_i |
|---|---|---|---|
| A, calibrated | p = 0.9 when right, every task | 0.105 | **0.568** |
| B, mediocre | p = 0.7 when right, every task | 0.357 | **0.316** |
| C, overconfident | p = 0.98 when right on 9, p = 0.98 wrong on 1 | 0.409 | **0.264** |
| D, lazy | always 0.6 | 0.673 | **0** |
| E, coin flip | always 0.5 | 0.693 | **0** |

Weights (single epoch, no EMA): A 49.5%, B 27.6%, C 23.0%, D 0%, E 0%. Calibration pays, overconfidence costs, and lazy or random play earns nothing.

## 6. Attack checklist (the reviewer subagent goes through this every phase)
| # | Attack | Defense | How we show it |
|---|---|---|---|
| 1 | Constant or base-rate reporting | Skill is measured against the π baseline, so it scores 0 | Sim: `lazy` miner gets weight ≈ 0 |
| 2 | Random reporting | Expected skill ≤ 0, clipped to 0 | Sim: `random` miner |
| 3 | Copying other miners | Per-miner opaque tokens and assignments; there's nothing to line up | Sim: `copier` miner that copies a random peer's verdict vector gets ≈ 0 |
| 4 | Sybil hotkeys | Each hotkey has to do the full audit work; registration burn; rewards don't grow faster than linearly | Argument plus sim with one honest operator running 3 hotkeys: total equals 3× the work |
| 5 | Telling decoys from real endpoints | Gateway opacity; real endpoints are unscored; production plan in §3 | Leak test plus documentation |
| 6 | Metadata leaks (headers, IDs, token usage, errors) | One engine, normalised responses | Phase 1 automated leak test |
| 7 | Latency as a tell | `latency_masked` variant | Sim: a timing-only classifier fails on masked decoys |
| 8 | Audit traffic gets detected | `evader` decoy punishes detectable auditing | Sim: a naive repeated-prompt miner scores worse than a stealthy one |
| 9 | Overspending on queries | Hard budget, 429 over budget | Gateway enforces it; tests |
| 10 | Validator cheating on ground truth | Hash commitment, then reveal after scoring | Verification script for miners |
| 11 | Validators copying weights | Commit-reveal weights (if available) and Yuma bonds | Documentation |
| 12 | Memorising decoys over epochs | New tokens every epoch, randomised variant mix, prompt-independent decoys | Sim across 50+ epochs |

## 7. Product aggregation (real endpoints)
- trust(endpoint) = Σ_i S_i · p_i(endpoint) / Σ_i S_i, using only miners with S_i above the 25th percentile *(tunable)*
- Published with the number of auditors, the number of queries, and a timestamp
- Wording is always statistical: "inconsistent with reference", never "cheating"

## 8. Reference miner (what we ship as the baseline)
- **Method:** a two-sample Model Equality Test (MMD with a Hamming string kernel, Gao et al. 2410.20247). It compares endpoint samples with samples from a local reference of the claimed model, using the same prompts and sampling settings.
- **Stealth:** many distinct prompts drawn from a varied pool, about 1–2 samples per prompt, normal temperatures, `n = 1`, paced requests. One completion per prompt is valid, because the test runs over (prompt, completion) pairs.
- **Calibration:** map the test statistic or p-value to `p_substituted` with a logistic calibration. Fit it offline on a local honest-versus-substituted simulation and save the fitted parameters.
- **Baseline adversarial miners shipped for the demo:** `lazy`, `random`, `copier`, `naive_repeat` (same prompt many times, gets caught by the evader), `timing_only`.

## 9. Parameters table (keep in sync with `litmus/config.py`)
| Name | Default | Notes |
|---|---|---|
| K decoys per miner per epoch | 10 | |
| M real endpoints | 0–3 | unscored |
| π range | 0.5–0.7 | sampled each epoch |
| B query budget per audit | 120 | |
| max_tokens | 64 | |
| clip | [0.02, 0.98] | |
| α (EMA) | 0.2 | |
| evader R, W | 3, 10 min | |
| mixed p | {0.1, 0.3, 0.5} | |
| audit deadline | 45 min after dispatch | must fit inside the testnet tempo; check the tempo |

## 10. References (verified; use these citations)
- Gao, Liang, Guestrin, "Model Equality Testing: Which Model Is This API Serving?", ICLR 2025, arXiv 2410.20247
- Cai, Shi, Zhao, Song, "Are You Getting What You Pay For? Auditing Model Substitution in LLM APIs", arXiv 2504.04715; code: github.com/sunblaze-ucb/llm-api-audit
- "Auditing Black-Box LLM APIs with a Rank-Based Uniformity Test", arXiv 2506.06975
- Shadow API audit, arXiv 2603.01919
- Boundary-probe / mixed-routing audit, arXiv 2605.29524
- GateScope (LLM API gateway auditing), arXiv 2604.21083
- Witkowski et al., "Incentive-Compatible Forecasting Competitions", arXiv 2101.01816
- Lambert et al., "Self-Financed Wagering Mechanisms for Forecasting", ACM EC 2008
- Dragos, "Three breaches, endless leaks: Your AI supply chain needs canaries" (blog, 2026)
