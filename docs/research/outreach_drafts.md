# Outreach drafts (to test willingness to pay)

Goal: find out whether people would pay for independent, continuous checks that an API serves
the real model. Ask about the problem first; keep it short; quote only verified evidence
(docs/research/2026-12-04_demand.md). Send from your own accounts; log every reply (even "no")
in the demand research file with the date.

## 1. Open-weight model maker (e.g. Moonshot's platform team)
> Hi, I saw K2 Vendor Verifier: you monitor third-party K2 APIs because vendor quality varies.
> I'm building an independent service that continuously checks whether each vendor's API behaves
> like the real weights, using many hidden auditors so vendors can't spot the tests. Results are
> public and verifiable. Two quick questions: is running your own verifier something you'd hand
> off to a neutral service, and is that worth paying for, especially in the weeks after a launch?

## 2. Agent or coding-tool builder
> Hi, I've seen production numbers where the same open model scored 90% vs 75% on GPQA depending
> on the host, and most hosts were 5–7 points worse on tool calls. How do you deal with provider
> variance today? If an independent service continuously flagged hosts whose API doesn't behave
> like the real model, would that be worth paying for, or do pinning and your own evals cover it?

## 3. Researcher who needs reproducible results
> Hi, quick question about reproducibility: when you run open models through third-party APIs,
> how do you know you're getting the real model? Would a public, continuously updated check of
> each provider (with confidence intervals and dates) change which providers you use or cite?

## 4. AI API gateway or router team (design partner)
> Hi, I use your gateway and follow the community. A question I keep seeing in agent communities is
> whether a model reached through a gateway behaves the same as the provider's own API. I'm building
> an independent check for exactly that: the same prompts, many runs, compared statistically with
> the reference, with hidden auditors so nobody can tune for the test. Would you be open to a free
> private audit of one popular model on your route versus the first-party API? You'd see the results
> first and decide whether anything is published. If the result is good, it's independent evidence
> you can point to.

## What counts as evidence
- A clear yes with a price range or budget owner: strong.
- "Yes, if it covered tool calls / long context": strong, and tells us what to build next.
- "We'd use it if free": useful for the public leaderboard, not revenue.
- "No, pinning is enough": counter-evidence; record it too.
