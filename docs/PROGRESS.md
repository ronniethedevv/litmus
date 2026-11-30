# PROGRESS — Litmus

## Current phase
Phase 0 (not started)

## Status log
| Date | Task | Result | Notes |
|---|---|---|---|

## Decisions
| Date | Decision | Reason | Approved by |
|---|---|---|---|
| 2026-11-30 | Track 1 (Build a Subnet), black-box LLM API auditor with decoy ground truth | Biggest prize pool; ground truth fits a 30%-weighted mechanism; existing verified-inference subnets (SN53, SN96, SN2, SN28) verify their own miners, not third-party APIs | Ronnie |
| 2026-11-30 | Bittensor v11, own HTTP + btauth/1 | v11 removed Axon/Dendrite/Synapse; the subnet template is archived | Ronnie |
| 2026-11-30 | Pay linear in skill (no rank/top-k) | Rank payouts push forecasters to exaggerate (arXiv 2101.01816) | Ronnie |

## API notes (verified Bittensor and tool calls)
| Call / command | Signature or usage | Checked against | Date |
|---|---|---|---|

## Waiting on Ronnie
- [ ] Join the Bittensor Discord; request test TAO for an owner wallet (enough for `btcli subnet burn-cost --network test`, plus about 10 test TAO for registering 6 hotkeys). Do this early; it can take days.
- [ ] Choose a CPU VPS (around 8 vCPU / 16 GB, Ubuntu 24.04) by Dec 15.
- [ ] (Optional, Phase 4) OpenRouter API key with a small budget for real-endpoint audits.

## Open questions
- Does v11 support weight commit-reveal and burning on our subnet's hyperparameters?
- What is the testnet tempo, and does the 45-min audit deadline fit inside it?

## Backlog (not now)
- Hosting decoys at varied addresses (production indistinguishability)
- Anchoring commitments on-chain
- Weighted-score wagering payouts (Lambert et al.)
- Canary-leak and tool-tamper mechanism
