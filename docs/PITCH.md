# Litmus: pitch and go-to-market

> **Draft (P5-T03).** Every number links to `results/`, the chain, or a reference in docs/02 §10.
> Paper figures were checked against the papers' own text on 2026-12-01. Before submission: add
> the live testnet and field-test numbers. Sections follow the official Track 1 criteria.

## The problem
Pay-as-you-go AI is sold through layers of providers, routers and resellers, and the buyer can't
see which model actually answered. Serving a quantized model, a smaller model, or a cheaper one
on part of the traffic saves the seller money and is invisible from outside.

- In summer 2024, 11 of 31 commercial Llama endpoints across nine providers served "different
  distributions than reference weights released by Meta", with each audit costing under $1
  (Gao, Liang, Guestrin, *Model Equality Testing*, ICLR 2025, arXiv 2410.20247).
- On MedQA, accuracy fell "from 83.82% with the official API to approximately 37.00% across all
  examined shadow APIs" (Zhang et al., CISPA, arXiv 2603.01919).
- Users running real traffic measure it. One production deployment of about 18 million messages
  found "First-party DeepSeek scored 90% on GPQA and 81% on TAU. DigitalOcean, serving the same
  published weights, scored 75% and 58%" (Umesh Malik, "Debugging OpenRouter in production",
  2026-09-12).
- It's still happening. In August 2026, Artificial Analysis launched an index measuring how much
  of an open-weight model's accuracy each API endpoint preserves: "Providers trade off accuracy
  to optimize for speed and cost. They quantize weights, write custom kernels and tune their
  inference stacks, and sometimes they simply ship bugs." For one model, "the most restrictive
  endpoints score half the reference or less" on a reasoning benchmark (Artificial Analysis,
  Endpoint Accuracy Index, 2026-08-04).
- Changing a model's behaviour is cheap. Hosting platforms openly sell modified versions of open
  models, e.g. a "rank-1 refusal-direction adapter on the official weights" sold under its own
  "Uncensored" name (phala.com, 2026-12). That one is disclosed; the same kind of change made
  silently, under the original model's name, is what Litmus's perturbed decoys represent.
- Software-only auditing of uncooperative providers is hard, and the strongest defenses need
  the provider's cooperation (Cai et al., arXiv 2504.04715). Litmus targets the providers that
  won't cooperate.
- Even honest sellers can't prove what they serve. The founder of a pay-per-call AI gateway told
  users: "It is very hard for us to PROVE that the model you are getting is the model we say
  you are getting. It would be nice if eventually we could prove these things so that users don't
  become suspicious that we are giving them lower quality models." Asking the model doesn't help:
  'it's easy for some fraudulent company to just put "You are gpt4o" for models that are inferior'
  (2025-06-25 and 2025-06-26; public community chat of a pay-per-call AI gateway, company unnamed; quotes and dates in docs/research/2026-12-04_demand.md).

## The market
- **Spend on model APIs is large and growing fast.** Enterprise model API spending "jump[ed] from
  $3.5 billion to $8.4 billion" between November 2024 and mid-2025, from a survey of over 150
  technical leaders (Menlo Ventures, 2025 Mid-Year LLM Market Update, 2025-07-31).
- **Routers move enormous volume across interchangeable providers.** On one router alone, weekly
  token volume went "from 0.5 trillion in the week of Jan 13, 2025 to 128.4 trillion in the week
  of Sep 14, 2026. Roughly a 250x increase in 20 months" (OpenRouter, "The Token State of Play",
  2026-09-22). Open-weight models, the ones any provider can host and quietly swap, held 27% of
  OpenRouter spend at the start of September 2026 (same source).
- **Who feels it first:** buyers who reach open-weight models through third-party providers and
  routers, because they can't check what they're served. That is the market Litmus addresses
  first; closed models served only by their own lab are out of scope until labs publish
  reference weights or cooperate.

## The product
An **equivalence check per endpoint**: does this API behave like the real model it advertises?
Whether the cause is a cheaper swap, undisclosed quantization or a misconfigured server, the buyer
gets a calibrated probability, refreshed every epoch, that the API is not serving the model it
advertises. Delivered as a free public leaderboard, an audit API
(`GET /trust/{endpoint}`) and continuous monitoring.

Asking a model what it is proves nothing. Litmus measures what it does.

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
4. **It's the cheaper way to audit continuously.** A single audit is cheap: Gao et al. ran each
   for under $1. What costs money is doing it all the time, for every endpoint, from many
   independent vantage points. A central audit company pays for staff and infrastructure whether
   or not its audits are any good; a subnet pays only for measured detection skill, at a price
   the market sets, and competition between miners pushes the cost of a good audit down. A
   miner needs no GPU: the reference auditor runs on CPU, and its model scorer peaked at
   0.95 GB of RAM (measured).

**Versus centralized benchmarking.** Artificial Analysis now publishes per-endpoint accuracy
for a few open-weight models (above). That validates the need, but it's one company running
known benchmarks from one place on a schedule. Benchmark prompts and a single vantage point are
exactly what a provider can learn to recognise and serve honestly; Litmus's evader decoys exist
to punish auditors that can be recognised. Litmus tests whether the *output distribution*
matches the reference, not just a benchmark score, with many independent auditors and ordinary-
looking prompts, continuously.

Existing inference-verification subnets (SN53 engy's activation fingerprints, SN96 Verathos's
hidden fp32 recompute, SN2 Dani Labs's zkML proofs) verify **their own miners**. SN28 gm attests
its own gateway and its routing to upstream APIs, but trusts the upstream model. Litmus audits
**third-party** endpoints from
the outside.

**Versus secure hardware (TEEs).** Some gateways now run models inside secure enclaves so users
can check that nobody reads their prompts. That makes privacy checkable. It doesn't settle which
model answered when the model is closed or a router sits in the path, and one such gateway's
founder still called proving the model "very hard" (source above). Privacy can now be checked. Which model you got still can't.

## Who pays
| Customer | Why they pay | Evidence |
|---|---|---|
| **Open-weight model makers** | third parties serving a degraded copy damage their model's reputation | Moonshot built and runs its own vendor checker for Kimi K2 "to monitor and enhance the quality of all K2 APIs" (MoonshotAI/K2-Vendor-Verifier) |
| **Agent and coding-tool builders** | tool calls and accuracy break on some providers of the same model | production analysis above: "Most other hosts underperformed first-party by 5-7 points on tool-calling tasks" |
| AI research labs | results through third-party APIs must be reproducible | — |
| Enterprises buying through resellers | proof they get the model in the contract | — |
| Honest providers | a public badge proves they serve the real model | a gateway founder wished they could "PROVE" which model users get (The problem, above) |
| Gateways checking their suppliers | they resell other companies' models and can't see what each supplier really serves | a gateway founder, on slow replies from the gateway's main host: "I'm not sure if [the host] is conclusively doing anything wrong or if it is just random noise" (2026-09-11; same source) |
| Routers and aggregators | a partner and data source more than a buyer: they are building their own quality routing | — |

**First offer: launch-week vendor monitoring for model makers.** Problems cluster right after a
new open model ships, when many vendors start serving it at once: OpenRouter's COO noted the
exception "is when a model is first released", and Moonshot built its vendor checker right after
Kimi K2 launched. A model maker buys independent, continuous checks of every vendor of its new
model for its first weeks, with public results that push vendors to fix problems.

**Monetization:** a subscription per monitored endpoint (continuous trust scores and alerts);
metered access to the audit API; a certification fee per provider and model (continuous audits
plus a public badge); later, pay-per-report over stablecoin rails. Prices will be set with design
partners rather than guessed here.

## Who pays the auditors, and why it lasts beyond emissions
- **Today: emissions.** Bittensor mints new tokens every block, and each subnet receives a share
  in its own token. Inside a subnet the default split is **41% miners, 41% validators and their
  stakers, 18% owner** (read from the testnet chain's `subnet_emission_weights`, 2026-12-01).
  Litmus routes the miners' 41% by measured skill: twice the skill, twice the share; guessers,
  copiers and lazy miners get nothing.
- **Validators' share pays for decoys.** Running decoys for large models needs GPUs. On mainnet
  that cost is what the validators' emission share pays for, so the expensive part of auditing
  is funded from day one.
- **Beyond emissions: revenue buys back the token.** Customer revenue (above) is used to buy the
  subnet's token on the market. That supports its price, so the miners' 41% is worth more, which
  attracts better auditors and better audits for customers. Emissions bootstrap the network;
  revenue is meant to sustain it.
- **Keeping good miners.** Pay is linear in skill, so a better method earns proportionally more;
  the entry cost is low (CPU only); and every epoch's leaderboard shows which methods work,
  so miners can see exactly where they stand.

## Go-to-market
**Target customers,** in order of how quickly they feel the pain: open-weight model makers, agent
and coding-tool builders, research labs, enterprises, then honest providers (table above).

**Acquisition channels:**
1. **The free public leaderboard is the lead magnet.** Each statistically significant finding
   ("endpoint X is inconsistent with the reference weights") is something buyers search for and
   share. Wording stays statistical, never accusations.
2. **Router integrations.** Routers choose between many interchangeable providers for the same
   model; a trust score per provider is a feature they can show their own customers. Approach
   2–3 routers as design partners first.
3. **Research labs, through the research itself.** The problem is documented in academic papers
   (Gao et al.; Zhang et al.); the open-source tooling and the published audit results reach
   the same community.
4. **Honest providers, through certification.** A provider that serves the real model gains from
   proving it; the badge turns their marketing budget into inbound demand.
5. **The Bittensor ecosystem.** Inference subnets and their users are natural early adopters of
   an independent check on the models they serve and buy.

**Roadmap to mainnet** (milestones below): testnet demo and field test (now) → a claimed model
that providers sell, with GPU decoys → public leaderboard with real endpoints → 2–3 design
partners → more claimed models and validators → mainnet registration.

## Roadmap
Testnet demo (this hackathon: decoys, plus a sealed field test on two Hugging Face-hosted APIs,
one genuine and one a cheaper swap) → a claimed model that providers actually sell
(about 7–9B and up; the 0.5B CPU model used here has no paid provider) with GPU-hosted decoys →
public leaderboard with real endpoints → design-partner pilots
→ decoys behind varied, realistic front ends (so they look like real providers) → mainnet.

## Competition
| Who | What they do | How Litmus differs |
|---|---|---|
| Artificial Analysis | Endpoint Accuracy Index: known benchmarks against a self-hosted reference, a few models | many independent auditors, ordinary-looking prompts, continuous, verifiable on-chain |
| Model makers' own checkers (e.g. Moonshot K2 Vendor Verifier) | one company checks vendors of its own model | neutral and multi-model; a model maker can be a customer instead of building and running one |
| Router quality routing | routers filter providers internally | independent of the router being judged; results are public |
| Research tools (e.g. KBF, Model Equality Testing) | methods, run as one-off audits | Litmus turns such methods into a continuously paid, competitive service |

## Risks, stated plainly
- **Willingness to pay is not yet proven.** The pain is documented, but people use free
  workarounds today (pinning a provider, router filters, public benchmarks, first-party APIs).
  Public chats show gateways want this proof, but none has said it would pay. Next step, after
  the hackathon: direct conversations with model makers, agent builders and gateways.
- **Counter-evidence:** OpenRouter's COO said in 2025 that they "don't have good evidence that
  providers are doing weird stuff that materially affects model accuracy", with the exception of
  newly released models. Litmus is framed as an equivalence check, useful for bugs and
  misconfiguration as much as for deliberate swaps.
- **Coverage:** today Litmus audits short chat completions. The loudest complaints are about tool
  calls and long inputs; decoys for both are the next mechanism extension.

## Honest limits
Small-share mixing (10% of traffic) is near-undetectable at a CPU-sized query budget; decoys
currently run on CPU, unlike GPU-served providers; on testnet there is a single validator.
Details: [docs/MECHANISM.md](MECHANISM.md) → Honest limits.
