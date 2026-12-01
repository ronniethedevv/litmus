# Submission pack (HackQuest, Track 1)

> **Draft (P5-T01/T04).** Fill every `___` from `results/<date>_testnet_summary.json` and the
> consistency report after the live run. Every number here must trace to `results/` or a
> reference in docs/02 §10. Deadline: Jan 12, 2027, 23:59 UTC+8 (16:59 WAT).

## Form fields

**Project name:** Litmus

**Track:** Track 1, Build a Subnet

**One-liner (≤ 140 chars):**
Paid AI APIs can quietly serve a cheaper model than you pay for. Litmus is a Bittensor subnet of auditors that catch them.

**Short description:**
When you pay for an AI model through an API, you can't see which model answered, and
independent audits have found endpoints serving something other than what they advertise
(11 of 31 commercial Llama endpoints in Gao et al., ICLR 2025). Litmus turns auditing into a
Bittensor competition. The validator runs decoy APIs whose cheating it controls (quantized
models, secret fine-tune-like tweaks, partial routing, and an evader that only behaves when it
detects an audit), so it knows the right answer and can score miners on calibrated log-loss
skill. Pay is linear in skill: guessing, copying and lazy answers earn nothing. Every epoch's
randomness is committed on-chain before it exists and revealed afterwards; anyone can verify a
whole epoch against the chain with one command, and with drand timelock commitments the chain
reveals the secret itself. Built on Bittensor v11: btauth/1 signed HTTP, ServeAxon,
SetChannelCommitment (plain and timelocked), SetWeights with commit-reveal.

**Repository:** https://github.com/ronniethedevv/litmus

**Testnet NetUID:** ___

**Demo video:** ___ (script: docs/DEMO_SCRIPT.md)

**Pitch / go-to-market:** docs/PITCH.md (plus docs/MECHANISM.md for the mechanism)

**Pre-existing code:** None. Everything was built during the hackathon, starting 2026-11-30.
Third-party libraries are listed in `pyproject.toml`.

## Results to quote (fill after the live run)
| Claim | Source | Value |
|---|---|---|
| Honest auditor weight per hotkey, simulated | results/2026-11-30_sim_aggregate.json | 23.8% |
| Lazy / random / copier / timing-only weight, simulated | same | 0% |
| Predicted honest share on the testnet line-up (pre-registered) | results/2026-11-30_testnet_prediction.json | 33.0% per honest hotkey |
| Live run length | results/___testnet_summary.json | ___ epochs, ___ h |
| Live honest incentive share | same | ___ |
| Live lazy incentive share | same | ___ |
| Live vs predicted ranking | consistency report (P3-T05) | ___ |

## X thread (community vote), draft
1. When you pay for an AI model through an API, you can't see which model answered. Audits
   keep finding endpoints that serve something else. We built Litmus, a Bittensor subnet that
   pays independent auditors to catch them. 🧵
2. The trick: the validator runs decoy APIs that secretly cheat (cheaper quantized weights,
   hidden tweaks, partial routing, or behaving only when audited). It knows the truth, so it
   can score auditors fairly.
3. Miners report a probability per endpoint and are paid in proportion to calibrated log-loss
   skill. In simulation with real model samples, lazy, random, copying and timing-only miners
   earn 0%.
4. The validator can't cheat either: it commits to its randomness on-chain before it exists,
   and anyone can verify a whole epoch against the chain with one command. With v11 drand
   timelocks, the chain reveals the secret itself.
5. Live on Bittensor testnet: NetUID ___. Code, simulations and results:
   github.com/ronniethedevv/litmus

## Project gallery description, draft
Litmus is a Bittensor subnet of independent auditors for paid AI APIs. Validators run decoy
endpoints whose cheating they control, so auditors can be scored on calibrated detection skill
and paid in proportion to it. Commit-reveal on-chain randomness makes every epoch verifiable.
Live on testnet (NetUID ___).

## Checklist status (2026-11-30)
| Item | Status |
|---|---|
| Overview and track | text above |
| Open-source repo with setup docs | README, scripts/deploy/README.md, docs/MINING.md |
| Working prototype | runs end to end in Docker and locally; testnet pending |
| Demo video | script drafted; record after the live run |
| Testnet NetUID | pending (VPS) |
| Pitch / GTM | docs/PITCH.md draft; pricing is a structure (free leaderboard, monitoring subscription, certification, pay-per-report) with amounts to set with design partners |
| Pre-existing code disclosure | README + text above |
| Incentive design evidence | docs/02 §6.1 (16 rows), docs/MECHANISM.md |
| 72 h live run + consistency report | pending; prediction committed |
| Honesty pass | to run on the final text: numbers traced, SIMULATED labels, docs/01 "claims to avoid" |
| Remove assistant files (Ronnie, 2026-12-01) | At submission, delete `CLAUDE.md`, `AGENTS.md` and `KICKOFF_PROMPT.md` from the repo (keep copies outside it). They stay in git history unless history is rewritten. Do this as the last commit, after the final honesty pass |
