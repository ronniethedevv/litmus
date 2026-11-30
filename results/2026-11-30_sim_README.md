# Simulation results, 2026-11-30 (P1-T09). SIMULATED.

> **Status after the Gate 1 review:** these runs evaluate the shipped calibration on the same bank instances it was fitted on (review M3), so honest skill is optimistic, and several §6 rows still lack evidence (review M5). They will be re-run after the Gate 1 fixes; treat the numbers as provisional.

All numbers below come from the `*_summary.json` / `*_epochs.csv` / `*_tasks.csv` files listed.
They are simulated: endpoints answer with **real-model sample scores** (Qwen2.5-0.5B-Instruct
Q8_0 decoys and secret substitutes, scored by the miner's local model), but no live network,
chain or wall-clock timing is involved. Latency follows the measured profile
(`2026-11-30_latency_mask.json`).

**Setup:** production assignment (`validator/assign.py`, D11/D12), scoring (`scoring/skill.py`,
D2/D3/D14), decoy routing incl. the real evader detector, B = 30, K = 8, N_max = 5 audited of
8 miners per epoch, 50 epochs. Honest miners use the shipped method (D19) and
`litmus/miner/engines/calibration_default.json`. Reproduce: `python scripts/run_sim.py --world
bank --epochs 50 --seed <s> [--scenario sybil]` after rebuilding the banks (PROGRESS Handover).

## Main scenario, 5 seeds (files `2026-11-30_sim_bank_{main,seed2..seed5}_*`)
| Strategy | Mean raw skill per epoch (range over hotkey-runs) | Mean weight, last 20 epochs (range over hotkey-runs) |
|---|---|---|
| honest_loglik (3 hotkeys per seed) | +0.209 (+0.151 … +0.283) | 0.297 (0.142 … 0.454) per hotkey |
| naive_repeat | +0.057 (−0.003 … +0.126) | 0.108 (0.018 … 0.223) |
| lazy | −0.076 | 0.000 in every seed |
| random | −0.410 | 0.000 in every seed |
| copier | −0.483 | 0.000 in every seed |
| timing_only | −0.374 | 0.000 in every seed |

Per seed, honest mean skill (average of the 3 honest hotkeys) ranges +0.190 … +0.243 and beats naive_repeat in 5/5 seeds (e.g. seed 1: +0.243 vs +0.089).

## Acceptance (ROADMAP P1-T09)
- **lazy / random / copier ≈ 0:** zero weight over the last 20 epochs in all 5 seeds. The random miner's EMA ends negative (D3: EMA of raw skill, clip only at weight time).
- **honest > naive_repeat and honest > timing_only on masked decoys** (seed 1 tasks, mean log loss on latency-masked substituted tasks, lower is better): honest 0.288, naive_repeat 0.704, timing_only 1.942.
- **Evader (D5 burst/repeat triggers):** fraction of evader-decoy queries answered by the honest model: stealthy honest miner 0.00, naive_repeat 0.90, timing_only 0.00. Naive_repeat's log loss on evader decoys is 1.649 vs 0.050 for the honest miner.

## Findings to be upfront about
- **Detectable auditing is penalised, not eliminated.** naive_repeat earns about 11% weight on average because repeating one prompt is statistically efficient on non-evader decoys (seed 1 log loss on perturbed: 0.253 vs honest 0.506). Its penalty comes from evader decoys, so it scales with the evader share of the variant mix (0.20, a D5 parameter). Caveat: repeated-prompt answers come from samples pooled across 2–4 instances of the same substitute type (`build_repeat_banks.py`), which may flatter naive_repeat slightly.
- **Sybil (§6 row 4; files `2026-11-30_sim_bank_sybil*`):** one operator with 3 honest hotkeys vs a solo honest miner, 5 seeds. Per-hotkey mean skill is operator +0.222 vs solo +0.189, the same method within noise. Total-to-solo weight ratio: median 3.28, mean 3.94 (one seed where the solo miner was unlucky gives 6.89). Weight is linear in per-hotkey skill, so k hotkeys earn about k times one. Not covered yet: sybils *colluding* by pooling samples across hotkeys (D10 per-task substitutes are the defence; still to simulate).

## Figures
- `2026-11-30_sim_bank_main_ema.png`: smoothed skill over 50 epochs, seed 1.
- `2026-11-30_sim_bank_main_weights.png`: weight share over the last 20 epochs, seed 1.
