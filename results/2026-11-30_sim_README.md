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

## Main scenario: 10 seeds, evader share 0.35 (D25)
| Strategy | Raw skill per epoch (nats/task) | Weight share per hotkey, last 20 epochs | Honest minus this strategy (skill) |
|---|---|---|---|
| honest_loglik | +0.234 [+0.221, +0.246] | 23.8% [22.3, 25.2] | — |
| paced_repeat | +0.216 [+0.186, +0.246] | 21.4% [17.0, 25.8] | +0.018 [-0.012, +0.048] |
| hybrid_timing | +0.054 [+0.025, +0.083] | 6.4% [3.1, 9.6] | +0.180 [+0.146, +0.213] |
| naive_repeat | -0.095 [-0.135, -0.055] | 0.8% [-0.2, 1.9] | +0.328 [+0.291, +0.365] |
| lazy | -0.080 [-0.099, -0.062] | 0.0% [0.0, 0.0] | +0.314 [+0.291, +0.337] |
| random | -0.408 [-0.440, -0.375] | 0.0% [0.0, 0.0] | +0.641 [+0.604, +0.679] |
| copier | -0.530 [-0.571, -0.490] | 0.0% [0.0, 0.0] | +0.764 [+0.724, +0.804] |
| timing_only | -0.822 [-0.871, -0.773] | 0.0% [0.0, 0.0] | +1.055 [+1.003, +1.108] |

Naive_repeat's weight per seed (last 20 epochs): 0% in 4 of 10 seeds, 0.2–0.6% in 4, and
3.4% / 3.7% in 2 seeds, where a run of epochs with few evader decoys lifted its EMA above zero.
The CI's negative lower end is a t-interval artifact over a non-negative quantity.

Mean log loss by decoy variant (lower is better):
| Strategy | honest | quantized | perturbed | mixed | evader |
|---|---|---|---|---|---|
| honest_loglik | 0.293 | 0.089 | 0.605 | 1.147 | 0.094 |
| paced_repeat | 0.292 | 0.087 | 0.362 | 1.221 | 0.336 |
| naive_repeat | 0.313 | 0.245 | 0.471 | 1.297 | 1.594 |
| hybrid_timing | 0.515 | 0.398 | 0.660 | 0.951 | 0.388 |
| timing_only | 1.407 | 1.434 | 1.411 | 1.343 | 1.437 |

Fraction of evader-decoy queries answered by the honest model (i.e. the miner tripped the evader):
honest 0.00, paced_repeat 0.14 [0.08, 0.20], naive_repeat 0.90, timing_only 0.00.

## Sybil (§6 row 4): 15 seeds
One operator runs 3 honest hotkeys next to a solo honest miner. Compared per hotkey (the
operator's mean minus the solo miner, per seed):
- skill: operator +0.241 [+0.230, +0.252], solo +0.225 [+0.200, +0.250]; difference
  +0.016 [-0.009, +0.041]
- weight share: operator +19.3% [18.6, 20.0], solo +18.3% [15.7, 20.9]; difference
  +1.0 points [-1.9, +4.0]

No significant per-hotkey advantage: splitting one auditor over three hotkeys earns three times
one auditor's share, not more. (An earlier 5-seed ratio-of-totals statistic swung between 2.8x and
3.9x on noise; the per-hotkey difference is the statistic we report.)

## Collusion (§6 row 14): 5 seeds
Two hotkeys of one operator share samples within each epoch (`Colluder`). Per-hotkey skill:
colluders +0.254 [+0.223, +0.286], solo honest +0.250 [+0.233, +0.267]; difference
+0.004 [-0.039, +0.048]: no gain from pooling (D10 per-task substitutes).

## Evader-share sweep (D5 → D25): raw skill per epoch, 3 seeds each
| Evader share of substituted decoys | honest | naive_repeat | paced_repeat |
|---|---|---|---|
| 0.20 | +0.198 [+0.160, +0.236] | +0.070 [-0.006, +0.146] | +0.239 [+0.199, +0.279] |
| 0.35 | +0.237 [+0.192, +0.282] | -0.041 [-0.075, -0.007] | +0.258 [+0.189, +0.326] |
| 0.50 | +0.269 [+0.189, +0.349] | -0.132 [-0.247, -0.016] | +0.315 [+0.240, +0.390] |

0.35 was chosen (D25): the smallest share in the sweep at which naive repetition has negative
skill (so zero weight) across the CI.

## What this shows, and what it doesn't
- **Gamers earn nothing:** lazy, random, copier and timing_only get 0% weight in every seed; naive
  repetition is driven to (near) zero.
- **Detectable auditing is penalised:** naive_repeat trips the evader on 90% of its evader-decoy
  queries; its skill is negative.
- **Timing is closed (D22):** the hybrid likelihood + timing miner does worse than the plain
  likelihood test.
- **Sybils and colluders gain nothing beyond linear:** per-hotkey skill and weight are equal
  within noise (15 and 5 seeds).
- **Paced repetition ties the reference method.** Repeating a few prompts slowly avoids the secret
  evader thresholds most of the time (caught on 14% of evader queries) and is statistically
  efficient on perturbed decoys. Over 10 seeds it earns slightly less than the reference method;
  the difference is inside the CI. We treat it as a legitimately competitive auditing method,
  which is the competition the subnet is meant to reward, not an exploit. Caveat: its
  repeated-prompt answers come from samples pooled across 2–4 instances of the same substitute
  type (`build_repeat_banks.py`), which may flatter it.
- **Not simulated:** a memorising miner (§6 row 12). The sample banks are finite and reused across
  epochs, so a memoriser would exploit an artifact that can't exist with fresh per-task
  substitutes (D10) and tokens (D11). Row 12 rests on that design argument.
- **Hard rungs:** mixed p = 0.1 is near chance for every method (held-out AUROC 0.54).

## Figures
- `2026-11-30_sim_bank_main_s1_ema.png`: smoothed skill over 50 epochs, seed 1.
- `2026-11-30_sim_bank_main_s1_weights.png`: weight share over the last 20 epochs, seed 1.
