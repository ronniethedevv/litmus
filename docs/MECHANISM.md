# Litmus: the incentive mechanism in five minutes

> **Draft (P4-T04).** Live testnet numbers are added after the 72-hour run. Everything marked
> SIMULATED comes from [`results/2026-11-30_sim_aggregate.json`](../results/2026-11-30_sim_aggregate.json);
> the full specification is [`docs/02_mechanism_spec.md`](02_mechanism_spec.md).

## The problem in one sentence
When you pay for an AI model through an API, you can't see which model actually answered, and
independent audits keep finding endpoints that serve something different: 11 of 31 commercial
Llama endpoints in Gao et al. (ICLR 2025, arXiv 2410.20247).

## The trick: the validator knows the answer
Grading auditors on real providers is impossible, because nobody knows the truth. So the
validator runs **decoy endpoints** that look like any OpenAI-compatible API, and it secretly
decides which ones cheat and how:

| Decoy | What it serves |
|---|---|
| honest | the claimed model (Qwen2.5-0.5B-Instruct) |
| quantized | a secret, per-task mix of lower-precision weights |
| perturbed | the claimed model plus a secret random low-rank adapter |
| mixed | honest or substitute at random, per request |
| evader | honest **only when traffic looks like an audit**, a substitute otherwise |

Substitutes are rebuilt per task every epoch from secret seeds, so no public file or past
epoch can be memorised. Miners reach decoys through opaque per-miner URLs at a gateway that
normalises every response, enforces a query budget (B = 30), a temperature floor and secret
sampling seeds.

## What miners do and how they're paid
1. Each audited miner gets K = 8 endpoints and reports, for each, the probability `p` that it is
   substituted.
2. **Score = log-loss skill over the miner's own baseline**: the best constant guess on its own
   tasks scores exactly 0. Guessing, answering "50%" or copying a base rate can't earn anything.
3. An exponential moving average smooths the skill (α = 0.2), so lucky epochs cancel out.
4. **Weight is linear in positive skill** (`w = max(0, S) / Σ max(0, S)`). There is no top-k
   payout, so there's no incentive to exaggerate confidence.
5. Only responsive miners are paid (a signed health check). Offline miners' scores decay. If
   no one has positive skill, the weight goes to the subnet owner, not to placeholder miners.

Worked example (spec §5.3, a unit test): with 6 of 10 tasks substituted, a calibrated miner
earns 49.5%, a mediocre one 27.6%, an overconfident one 23.0%, and lazy or coin-flip miners 0%.

## Why the validator can't cheat either
- Before each epoch's randomness exists, the validator commits on-chain to a hash of its secret
  seed, the miner set and the mechanism config (`SetChannelCommitment`).
- The schedule (who audits what, which decoys cheat) is derived from that seed and a **future
  block hash**, so the validator can't pick favourable outcomes.
- Afterwards it reveals everything. One command checks a whole epoch against chain state
  (`scripts/verify_epoch.py --netuid N --validator <hotkey> --epoch E`): the commitment the
  chain held just before the randomness block, when it landed, the block hash, the full
  schedule re-derivation, the timelock reveal, and optionally your own score and receipt.
- Next step (D28, code ready): the secret is also sealed with drand timelock encryption, so the
  chain itself reveals it and a validator can't withhold the reveal.

## Attacks and what happened to them (SIMULATED, 10 seeds × 50 epochs, real-model samples)
| Strategy | Skill per epoch (nats/task) | Weight per hotkey |
|---|---|---|
| Honest auditor (shipped likelihood test) | +0.234 [+0.221, +0.246] | 23.8% |
| Paced repeated prompts (a legitimate competing method) | +0.216 [+0.186, +0.246] | 21.4% |
| Likelihood + timing hybrid | +0.054 [+0.025, +0.083] | 6.4% |
| Naive repeated prompts (trips the evader) | −0.095 [−0.135, −0.055] | 0.8% |
| Lazy | −0.080 [−0.099, −0.062] | 0% |
| Random | −0.408 [−0.440, −0.375] | 0% |
| Copier | −0.530 [−0.571, −0.490] | 0% |
| Timing only | −0.822 [−0.871, −0.773] | 0% |

- **Sybils:** one operator running 3 hotkeys earns the same per hotkey as a solo miner
  (difference +1.0 points [−1.9, +3.9], 15 seeds). Splitting work across hotkeys gains nothing.
- **Collusion:** two hotkeys pooling samples gain nothing (+0.004 [−0.039, +0.048] skill).
- **Detectable auditing:** the naive repeater is served the honest model on 90% of its queries
  to evader decoys, so it misjudges them.
- **Timing:** every decoy response is padded to a common latency distribution; per-token
  latency differs by about 2% across decoy types on the real model.

Brackets are 95% confidence intervals over independent seeds. Write-up:
[`results/2026-11-30_sim_README.md`](../results/2026-11-30_sim_README.md).

## Honest limits
- A cheap model mixed into only 10% of requests is near-undetectable at our CPU-sized budget.
- Paced repetition roughly ties the reference method; the simulation may flatter it.
- Decoys run on CPU next to the gateway. Real GPU providers differ in content and speed, so on
  mainnet decoys should sit behind varied, realistic front ends.
- Memorising decoys across epochs is ruled out by design (fresh secret substitutes and tokens),
  not by simulation.
- On testnet we run the only validator; penalties for a validator that aborts epochs need
  multiple validators.

## Live testnet
*Pending (Phase 3).* The prediction for the exact live line-up was committed before the run:
[`results/2026-11-30_testnet_prediction.json`](../results/2026-11-30_testnet_prediction.json).
