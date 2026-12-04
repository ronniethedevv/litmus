# 01 — Project overview

## One line
**Litmus is a decentralized "mystery shopper" for paid AI APIs.** Miners audit endpoints to check whether they serve the model they advertise. The validator plants decoy endpoints whose cheating it controls, so it knows the right answer.

## The problem
Pay-as-you-go AI is sold through layers of providers, routers and resellers. The buyer can't see which model actually answered. Cutting costs is tempting: serve a quantized model, swap in a smaller one, route a share of traffic to something cheaper, or behave honestly only when someone seems to be testing.

Evidence (cite these exact sources; don't embellish):
- **Model Equality Testing** (Gao, Liang, Guestrin, ICLR 2025, arXiv 2410.20247): **11 of 31** commercial Llama endpoints (four Llama models, nine providers, summer 2024) served output distributions different from Meta's reference weights; each audit cost under $1. Checked against the paper PDF (v2), 2026-12-01.
- **Shadow API audits** (Zhang et al., CISPA, "Real Money, Fake Models", arXiv 2603.01919, March 2026): 17 shadow APIs, used in 187 academic papers, checked against the official APIs they claim to resell (verified via the paper's HTML text on huggingface.co/papers, 2026-12-01). On MedQA, Gemini-2.5-flash scored 83.82% through the official API and about 37% through shadow APIs.
- **KBF: Knowledge Boundary as Fingerprint** (Fang et al., arXiv 2605.29524, checked on arxiv.org 2026-12-04): "Field audits flag 7 of 28 endpoints across six platforms as statistically inconsistent with their references"; 95% detection at a substitution rate as low as 15% in mixed-routing simulations; about $0.67 per online audit. (Earlier notes said "7 of 27" and "5–10%"; both were wrong.)
- **Cai et al.** (arXiv 2504.04715, Berkeley): formalizes model-substitution auditing. Software detection is weak against adversaries; the authors point to TEEs as the most actionable defense for providers that cooperate.
- **Malicious router study** (Liu et al., "Your Agent Is Mine", arXiv 2604.08407, April 2026): 9 routers injected malicious code, 17 touched researcher-owned AWS canary credentials, and 1 drained ETH from a researcher-owned key. *These figures come from secondary coverage; check them against the paper before using them in the pitch.*
- **Dragos canary study** (HD Moore, Dragos, Jul–Nov 2026, https://www.dragos.com/blog/ai-supply-chain-security-canary-tokens): about 2 million prompts carrying canary secrets; evidence that data from at least 3 AI providers was exposed.

## Why existing subnets don't cover this
Several Bittensor subnets already verify inference. Each one verifies **its own miners**:
- SN53 engy: TOPLOC activation fingerprints on its miners' responses, weights pinned by a Merkle root (github.com/hanlinai/engy)
- SN96 Verathos: since 2026-10-15 "Verathos Decide", validators recompute a hidden sample of its operators' requests in fp32 and compare probability vectors; the earlier design used commitments plus canary audits (github.com/verathos-ai/verathos)
- SN2 Dani Labs (formerly Omron / DSperse): zkML proof-of-inference from its miners (github.com/inference-labs-inc/subnet-2)
- SN28 gm (SayGM): a TEE gateway that attests its miners' runtime and routing to upstream APIs, but trusts that the upstream serves the advertised model (github.com/taostat/gm-miner)

Checked 2026-12-01 against each project's README. Closest overlap seen: "ProviderRank", a pitch (no repo or netuid found) to rank provider endpoints for the same model on latency, success and schema; no mention of substitution detection. Watch it.

None of them audits **third-party** endpoints from the outside: OpenAI-compatible resellers, router providers, shadow APIs. Those are black boxes that won't cooperate. Litmus is the external auditor.

## The commodity
A calibrated probability, per endpoint per epoch, that the endpoint is not serving its advertised model. These are aggregated into public trust scores and an audit API.

## Why it needs Bittensor (the 10% suitability criterion)
1. **Auditors must be hard to fingerprint.** A dishonest provider who spots audit-like traffic can send it to the genuine model (arXiv 2506.06975 designs specifically against this). One audit company is one recognisable traffic source. Many independent miners with different IPs, regions, prompt styles and timing are much harder to spot.
2. **Better auditing methods emerge from competition.** Miners compete on detection skill against decoys that keep changing, including decoys that evade detection on purpose. That pushes methods forward faster than a single team would.
3. **Ground truth stays honest.** The validator commits to each decoy schedule (by hash) before an epoch and reveals it afterwards, so anyone can check the scoring.

## Target customers and go-to-market (10%)
- **Wedge:** a free public leaderboard of providers serving popular open-weight models, showing which endpoints match their reference.
- **Paying customers:**
  - AI research labs, who need reproducible results through third-party APIs
  - enterprises buying through resellers
  - routers and aggregators, who want to certify their providers
  - agent platforms
- **Monetization:**
  - audit API and continuous monitoring subscriptions
  - provider certification: providers pay to be audited, like a security audit, and display a badge
  - pay-per-report over stablecoin or x402 rails later
- **Revenue use:** fund subnet alpha buybacks, so the subnet doesn't depend on emissions alone (part of the sustainability criterion).
- **Roadmap to mainnet:** testnet demo → public leaderboard with real endpoints → design-partner pilots → mainnet registration.

## Judging map (Track 1)
*Weights confirmed on the official HackQuest page (Prizes & Judging tab, screenshots from Ronnie, 2026-12-01). The official descriptions are in docs/06_submission_checklist.md.*
| Criterion | Weight | Where we earn it |
|---|---|---|
| Incentive mechanism design | 30% | docs/02. Decoy ground truth, log-loss skill over a baseline, pay proportional to score (not rank), hidden assignments per miner, committed schedules, secret per-epoch substitutes, an evader decoy that rewards stealthy auditing |
| Technical execution | 25% | Working testnet subnet; the simulator and live run show the same miner ranking the spec predicts; adversarial miners shown earning zero |
| Market relevance | 15% | The evidence above, plus a clear difference from SN53, SN96, SN2 and SN28 |
| Suitability for Bittensor | 10% | Auditor fingerprinting argument and competition on methods |
| Scalability and sustainability | 10% | Revenue model, buybacks, decoys that scale to many claimed models |
| Go-to-market | 10% | Leaderboard wedge, customer list, pricing sketch, mainnet roadmap |

## Claims to avoid (unverified; keep them out of the pitch)
- "OpenRouter dropped providers because of the Dragos research." This couldn't be verified.
- Any market size figure without a source.
- "Shadow APIs typically charge 50–90% below official rates." Previously sourced to dev.to; not confirmed in arXiv 2603.01919 (only search summaries were checked, because arxiv.org is blocked from the cloud session).
- "Performance gaps of up to 47 points." Use the paper's exact MedQA figures instead.
- Any statement that a named provider cheats, unless our own committed results show it and the wording is statistical ("inconsistent with reference at p < x").
