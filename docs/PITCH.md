# Litmus: pitch and go-to-market

> **Draft (P5-T03).** Every number links to `results/` or a reference in docs/02 §10.
> Before submission: (1) add the live testnet numbers; (2) confirm the figures marked † against
> the primary paper text (arxiv.org was blocked from the build environment, so they were
> checked through search results only).

## The problem
Pay-as-you-go AI is sold through layers of providers, routers and resellers, and the buyer can't
see which model actually answered. Serving a quantized model, a smaller model, or a cheaper one
on part of the traffic saves the seller money and is invisible from outside.

- In summer 2024, 11 of 31 commercial Llama endpoints across nine providers served "different
  distributions than reference weights released by Meta", with each audit costing under $1
  (Gao, Liang, Guestrin, *Model Equality Testing*, ICLR 2025, arXiv 2410.20247).
- On MedQA, accuracy fell "from 83.82% with the official API to approximately 37.00% across all
  examined shadow APIs" (Zhang et al., CISPA, arXiv 2603.01919).
- Software-only auditing of uncooperative providers is hard, and the strongest defenses need
  the provider's cooperation (Cai et al., arXiv 2504.04715). Litmus targets the providers that
  won't cooperate.

## The product
A **trust score per endpoint**: a calibrated probability, refreshed every epoch, that an API
is not serving the model it advertises. Delivered as a free public leaderboard, an audit API
(`GET /trust/{endpoint}`) and continuous monitoring.

## How it works
Independent miners audit APIs. To pay them fairly, the validator runs decoy APIs where it
secretly controls the cheating, so it knows the right answer, and scores miners on calibrated
log-loss skill. Details and evidence: [docs/MECHANISM.md](MECHANISM.md).

Simulated with real-model samples (10 seeds × 50 epochs,
[results/2026-11-30_sim_aggregate.json](../results/2026-11-30_sim_aggregate.json)): the
shipped honest auditor earns 23.8% of the weight per hotkey; lazy, random, copying and
timing-only miners earn 0%; a detectable auditor earns 0.8%; sybils and colluders gain nothing
beyond linear.

Live testnet: *NetUID and results pending (Phase 3)*.

## Why it has to be Bittensor
1. **Auditors must be hard to fingerprint.** A dishonest provider that recognises audit
   traffic can route it to the genuine model. One audit company is one recognisable traffic
   source; many independent miners with their own machines, prompts and timing are not.
2. **Methods improve through competition.** Miners compete on detection skill against decoys
   that change every epoch, including decoys that try to evade detection.
3. **The grader is checkable.** The validator commits to each epoch's secret on-chain before the
   randomness exists and reveals it afterwards; any miner can recompute its own score. With
   drand timelock commitments (v11), the chain itself opens the secret.

Existing inference-verification subnets (SN53 engy's activation fingerprints, SN96 Verathos's
hidden fp32 recompute, SN2 Dani Labs's zkML proofs) verify **their own miners**. SN28 gm attests
its own gateway and its routing to upstream APIs, but trusts the upstream model. Litmus audits
**third-party** endpoints from
the outside.

## Who pays
| Customer | Why they pay |
|---|---|
| AI research labs | results through third-party APIs must be reproducible |
| Enterprises buying through resellers | proof they get the model in the contract |
| Routers and aggregators | certify the providers they route to |
| Agent platforms | pick providers by measured trust, not claims |

**Revenue:** monitoring subscriptions and the audit API; provider certification (providers pay
to be audited continuously and display a badge); later, pay-per-report over stablecoin rails.
Prices will be set with design partners. **Sustainability:** revenue funds subnet alpha
buybacks, so the subnet doesn't depend on emissions alone.

## Go-to-market
1. **Wedge:** a free public leaderboard of providers serving popular open-weight models, with
   statistical wording ("inconsistent with the reference at p < x"), never accusations.
2. **Design partners:** 2–3 routers or labs piloting monitoring on the endpoints they use.
3. **Certification:** providers opt in to continuous audits and a public badge.
4. **Scale:** more claimed models (each needs only its public weights to build decoys), more
   validators, mainnet registration.

## Roadmap
Testnet demo (this hackathon: decoys, plus a sealed field test on two Hugging Face-hosted APIs,
one genuine and one a cheaper swap) → a claimed model that providers actually sell
(about 7–9B and up; the 0.5B CPU model used here has no paid provider) with GPU-hosted decoys →
public leaderboard with real endpoints → design-partner pilots
→ decoys behind varied, realistic front ends (so they look like real providers) → mainnet.

## Honest limits
Small-share mixing (10% of traffic) is near-undetectable at a CPU-sized query budget; decoys
currently run on CPU, unlike GPU-served providers; on testnet there is a single validator.
Details: [docs/MECHANISM.md](MECHANISM.md) → Honest limits.
