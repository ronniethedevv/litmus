# Simulation results, 2026-11-30 (P1-T09, after the Gate 1 fixes). SIMULATED.

Every number below comes from `2026-11-30_sim_aggregate.json` (`scripts/aggregate_sims.py`), which
aggregates the per-run `2026-11-30_sim_bank_<tag>_summary.json` files. Brackets are 95%
Student-t confidence intervals over independent 50-epoch seeds.

**What is simulated:** endpoints answer with **real-model sample scores**: Qwen2.5-0.5B-Instruct
Q8_0 decoys and secret substitutes (D15 ladder), scored by the miner's local model. Latency is
drawn from the measured padded-latency distribution (D22, `2026-11-30_latency_pad.json`). The
production code for assignment (D11/D12/D23 secret evader thresholds), routing, evader detection
(with the 1,817-prompt benchmark list) and scoring (D2/D3/D14/D21) is used throughout. Honest
miners use the shipped method (D19) and a calibration fitted on the *other* half of the decoy
instances (M3, `2026-11-30_calibration_split.json`). B = 30, K = 8, 5 of 10 miners audited per epoch.

## Main scenario: 10 seeds
| Strategy | Raw skill per epoch (nats/task) | Weight share per hotkey, last 20 epochs | Honest minus this strategy (skill) |
|---|---|---|---|
| honest_loglik | +0.198 [+0.186, +0.211] | 22.4% [21.1, 23.7] | — |
| paced_repeat | +0.201 [+0.165, +0.236] | 22.5% [18.3, 26.7] | -0.002 [-0.037, +0.032] |
| naive_repeat | +0.029 [-0.001, +0.059] | 5.2% [2.3, 8.1] | +0.169 [+0.145, +0.194] |
| hybrid_timing | +0.031 [-0.008, +0.070] | 5.1% [1.0, 9.3] | +0.168 [+0.127, +0.208] |
| lazy | -0.080 [-0.103, -0.058] | 0.0% [0.0, 0.0] | +0.279 [+0.253, +0.305] |
| random | -0.400 [-0.438, -0.361] | 0.0% [0.0, 0.0] | +0.598 [+0.561, +0.635] |
| copier | -0.501 [-0.552, -0.450] | 0.0% [0.0, 0.0] | +0.699 [+0.649, +0.750] |
| timing_only | -0.813 [-0.894, -0.731] | 0.0% [0.0, 0.0] | +1.011 [+0.929, +1.093] |

Mean log loss by decoy variant (lower is better):
| Strategy | honest | quantized | perturbed | mixed | evader |
|---|---|---|---|---|---|
| honest_loglik | 0.353 | 0.092 | 0.521 | 0.990 | 0.097 |
| paced_repeat | 0.340 | 0.096 | 0.299 | 1.114 | 0.297 |
| naive_repeat | 0.367 | 0.235 | 0.449 | 1.110 | 1.410 |
| hybrid_timing | 0.553 | 0.392 | 0.643 | 0.863 | 0.397 |
| timing_only | 1.383 | 1.449 | 1.417 | 1.280 | 1.542 |

Fraction of evader-decoy queries answered by the honest model (i.e. the miner tripped the evader):
honest 0.00, paced_repeat 0.14, naive_repeat 0.90, timing_only 0.00.

## Sybil (§6 row 4): 5 seeds
One operator runs 3 honest hotkeys next to a solo honest miner. Per-hotkey skill: operator
+0.206 [+0.170, +0.242], solo +0.195 [+0.136, +0.255]. Operator total / solo weight: median
3.02 (3.00 = linear; per seed 3.73, 2.83, 2.84, 3.89, 3.02).

## Collusion (§6 row 14): 5 seeds
Two hotkeys of one operator share samples within each epoch (`Colluder`). Per-hotkey skill:
colluders +0.209 [+0.190, +0.227], solo honest +0.215 [+0.192, +0.238]; difference
-0.006 [-0.040, +0.027]: no gain from pooling (D10 per-task substitutes).

## Evader-share sweep (D5): raw skill per epoch, 3 seeds each
| Evader share of substituted decoys | honest | naive_repeat | paced_repeat |
|---|---|---|---|
| 0.20 | +0.197 [+0.159, +0.235] | +0.055 [-0.080, +0.191] | +0.188 [-0.037, +0.412] |
| 0.35 | +0.237 [+0.192, +0.282] | -0.041 [-0.075, -0.007] | +0.258 [+0.189, +0.326] |
| 0.5 | +0.269 [+0.189, +0.349] | -0.132 [-0.247, -0.016] | +0.315 [+0.240, +0.390] |

## What this shows, and what it doesn't
- **Gamers earn nothing:** lazy, random, copier and timing_only get 0% weight in every seed.
- **Detectable auditing is penalised:** naive_repeat trips the evader on 90% of its evader-decoy queries and earns about 5% weight at the default evader share. At evader share 0.35 its skill turns negative (zero weight).
- **Timing is closed (D22):** the hybrid likelihood + timing miner does worse than the plain likelihood test.
- **Sybils and colluders gain nothing beyond linear:** per-hotkey skill is equal within noise.
- **Paced repetition ties the reference method.** Repeating a few prompts slowly avoids the secret evader thresholds most of the time (caught on 14% of evader queries) and is statistically efficient on perturbed decoys. It earns the same as honest within the CI and doesn't beat it. We treat it as a legitimately competitive auditing method, which is the competition the subnet is meant to reward, not as an exploit. Caveat: its repeated-prompt answers come from samples pooled across 2–4 instances of the same substitute type (`build_repeat_banks.py`), which may flatter it.
- **Not simulated:** a memorising miner (§6 row 12). The sample banks are finite and reused across epochs, so a memoriser would exploit an artifact that can't exist with fresh per-task substitutes (D10) and tokens (D11). Row 12 rests on that design argument.
- **Hard rungs:** mixed p = 0.1 is near chance for every method (held-out AUROC 0.54).

## Figures
- `2026-11-30_sim_bank_main_s1_ema.png`: smoothed skill over 50 epochs, seed 1.
- `2026-11-30_sim_bank_main_s1_weights.png`: weight share over the last 20 epochs, seed 1.
