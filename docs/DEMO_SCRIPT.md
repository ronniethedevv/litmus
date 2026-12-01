# Demo video script (3–5 min)

> **Draft (P5-T02).** Shots marked LIVE are recorded after the testnet run. Every number said
> on camera must match a file in `results/` (listed per scene). Recording: phone screen capture
> of an SSH session plus the leaderboard page; voice-over read from this script.

## Scene 1: the problem (0:00–0:35)
**On screen:** a plain chat request to an "OpenAI-compatible" endpoint, and the reply.
**Voice-over:**
"When you pay for an AI model through an API, you get text back, but you can't see which model
wrote it. Researchers who checked found that 11 of 31 commercial endpoints for a popular open
model served something different from the real weights. Cheaper substitutes are invisible to
the buyer. Litmus is a Bittensor subnet that catches them."
**Source:** Gao et al., ICLR 2025, arXiv 2410.20247 (docs/02 §10).

## Scene 2: the trick, decoys (0:35–1:30)
**On screen:** the decoy table from docs/MECHANISM.md, then the gateway URL shape
(`/e/<opaque token>/v1/chat/completions`).
**Voice-over:**
"How do you pay auditors when nobody knows the truth? Our validator runs decoy APIs, and it
secretly decides which ones cheat: a quantized model, a model with secret tweaks, random mixing,
or an evader that only behaves when it thinks it's being audited. Miners get opaque URLs and a
query budget, and report a probability that each endpoint is a fake. Because the validator knows
the answer, it can score them."

## Scene 3: scoring that can't be gamed (1:30–2:15)
**On screen:** the simulated results table and `results/2026-11-30_sim_bank_main_s1_weights.png`.
**Voice-over:**
"Miners are scored on log-loss skill against their own baseline, and paid in proportion to it.
Guessing scores zero. In simulation with real model samples, the honest auditor earns about 24%
of the weight per hotkey; lazy, random, copying and timing-only miners earn nothing; and a miner
that audits so obviously that the evader spots it ends up near zero."
**Sources:** results/2026-11-30_sim_aggregate.json (honest 23.8%; lazy, random, copier,
timing_only 0%; naive_repeat 0.8%).

## Scene 4: the validator can't cheat either (2:15–2:50)
**On screen (LIVE):** `python scripts/verify_epoch.py --netuid <N> --validator <hotkey> --epoch <E>`
printing a column of PASS lines (commitment on chain, committed before randomness, block hash,
derivation, timelock reveal).
**Voice-over:**
"Before each round, the validator commits on-chain to its secret, and the schedule comes from a
block hash that doesn't exist yet. Afterwards it reveals everything, and any miner can re-run the
whole schedule and check its own score."

## Scene 5: live on testnet (2:50–3:50)
**On screen (LIVE):** `bash scripts/deploy/services.sh status` (all active),
`python scripts/deploy/chain_setup.py status` (NetUID, 6 neurons), then the leaderboard page
with skill over time and on-chain incentive.
**Voice-over (fill in from results/<date>_testnet_summary.json):**
"This is subnet NetUID ___ on testnet after ___ hours: three honest miners, one naive auditor,
one lazy miner. The honest miners hold ___% of the incentive; the lazy miner holds ___. Before
the run, we committed a prediction from the simulator; here's how the live run compares: ___."
**Sources:** results/<date>_testnet_summary.json; results/2026-11-30_testnet_prediction.json.

## Scene 6: why Bittensor, and who pays (3:50–4:30)
**On screen:** a slide with the customer list and the mainnet roadmap (docs/PITCH.md).
**Voice-over:**
"One audit company is one recognisable traffic source; a dishonest provider can learn to spot
it. Many independent miners, competing on detection skill, are much harder to fool. The wedge
is a free public leaderboard of providers; revenue comes from monitoring subscriptions and
provider certification, which funds alpha buybacks."

## Scene 7: close (4:30–4:45)
**On screen:** repo URL and NetUID.
**Voice-over:** "Litmus: independent auditors for paid AI APIs. The code, the simulations and
the testnet subnet are all open."
