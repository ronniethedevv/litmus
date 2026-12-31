# Litmus

### Independent auditors for paid AI APIs, as a Bittensor subnet.

> When you pay for an AI model through an API, you get text back but can't see which model wrote
> it. Litmus pays a network of miners to find out, and grades them against decoys whose answer
> only the validator knows.

**Built for:** 2026 Bittensor Global Hackathon · Track 1, Build a Subnet · Bittensor v11 · License MIT

**Testnet NetUID:** pending (live run in progress)

**Read next:** [Mechanism in five minutes](docs/MECHANISM.md) · [Run a miner](docs/MINING.md) · [Pitch](docs/PITCH.md) · [Full specification](docs/02_mechanism_spec.md)

---

## The problem
Pay-as-you-go AI is sold through layers of providers, routers and resellers, and the buyer only
ever sees the text that comes back. Serving a quantized model, a smaller model, or a cheaper one
on part of the traffic saves the seller money and is invisible from outside. It's not
hypothetical: in summer 2024, **11 of 31** commercial Llama endpoints across nine providers
served a different output distribution from Meta's reference weights
([Gao et al., ICLR 2025](https://arxiv.org/abs/2410.20247)). It's still happening: one
production deployment of about 18 million messages measured the same DeepSeek model at 90% on
GPQA from its maker and 75% from another host serving the same weights
([production analysis, Sept 2026](https://umesh-malik.com/blog/openrouter-production-provider-bugs)).

Whatever the cause (a cheaper swap, undisclosed quantization or a misconfigured server), the
buyer's question is the same: **does this API behave like the real model?** Litmus answers it.

Checking one endpoint once is a research project. Checking every endpoint, continuously, without
the provider noticing it's being tested, needs many independent auditors and a fair way to pay
them. That's the part Bittensor solves.

## How it works: the journey of one epoch
1. **The validator commits first.** Before the epoch's randomness exists, it publishes a hash of
   its secret seed on-chain, together with the miner set and the mechanism settings.
2. **A future block decides everything.** Once the randomness block lands, the seed and that
   block's hash decide who is audited, which decoys cheat and how. The validator can't pick
   favourable outcomes.
3. **Decoys look like any API.** Each miner gets eight OpenAI-compatible endpoints behind opaque
   URLs. Some serve the real model; others serve a secret quantized mix, a model with secret
   tweaks, a random mix of both, or an *evader* that behaves only when it detects an audit.
4. **Miners audit within a budget.** 30 queries per endpoint, temperature floored, seeds
   replaced, so exact-match tricks don't work. Each miner reports the probability that each
   endpoint is a substitute.
5. **Calibrated skill gets paid.** Score is log-loss skill against the miner's own baseline,
   smoothed over epochs. Weight is linear in positive skill: guessing, copying and lazy answers
   earn nothing.
6. **Everything is revealed.** The validator publishes its seed and schedule, and anyone can
   re-check the whole epoch against the chain with one command.

```mermaid
sequenceDiagram
    participant V as Validator
    participant C as Bittensor chain
    participant G as Gateway + decoys
    participant M as Miner
    V->>C: commit hash(seed), miner set, config
    C-->>V: randomness block hash
    V->>G: build this epoch's secret decoys
    V->>M: signed audit batch (opaque URLs)
    M->>G: paced queries within budget
    M-->>V: signed verdicts (P[substituted])
    V->>C: set weights (commit-reveal)
    V->>C: reveal seed and schedule
```

## What each defence stops
| Attack | Defence | Evidence |
|---|---|---|
| Guessing, base rates, answering 0.5 | Skill is measured against each miner's own baseline; any constant scores ≤ 0 | lazy and random miners get 0% weight in every simulated seed |
| Copying other miners | Per-miner opaque tokens and assignments; nothing to line up | copier gets 0% |
| Spotting decoys by metadata | One response builder for every variant; usage recomputed with the claimed tokenizer | leak-test classifiers at chance level |
| Spotting decoys by speed | Every decoy response padded to a common latency distribution | timing-only miner gets 0%; per-token latency within about 2% across decoy types |
| Detectable auditing | Evader decoys behave honestly only when traffic looks like an audit, with secret per-epoch thresholds | naive repeater served the honest model on 90% of its evader queries |
| Exact-matching a local copy | Temperature floor, secret seeds and per-task secret substitutes | greedy exact-match does no better than chance |
| Sybils and collusion | Every hotkey does the full work; per-task substitutes | no per-hotkey gain (below) |
| A cheating validator | Seed committed on-chain before the randomness exists; full reveal; verdict receipts | `scripts/verify_epoch.py` re-derives the whole epoch |

All 16 rows, with sources: [spec §6.1](docs/02_mechanism_spec.md).

## The measured result (SIMULATED)
Simulated miners audit endpoints that answer with **real-model samples**: Qwen2.5-0.5B-Instruct
decoys and secret substitutes, scored by the shipped auditor.
Source: [`results/2026-11-30_sim_aggregate.json`](results/2026-11-30_sim_aggregate.json) ·
write-up: [`results/2026-11-30_sim_README.md`](results/2026-11-30_sim_README.md).

<!-- litmus:begin sim-table -->
| Miner strategy | Skill per epoch (nats/task) | Weight per hotkey |
|---|---|---|
| Honest auditor (shipped likelihood test) | +0.234 [+0.221, +0.246] | 23.8% |
| Paced repeated prompts | +0.216 [+0.186, +0.246] | 21.4% |
| Likelihood + timing hybrid | +0.054 [+0.025, +0.083] | 6.4% |
| Naive repeated prompts (trips the evader) | -0.095 [-0.135, -0.055] | 0.8% |
| Lazy | -0.080 [-0.099, -0.062] | 0.0% |
| Random | -0.408 [-0.440, -0.375] | 0.0% |
| Copier | -0.530 [-0.571, -0.490] | 0.0% |
| Timing only | -0.822 [-0.871, -0.773] | 0.0% |
<!-- litmus:end sim-table -->

<!-- litmus:begin sim-robustness -->
- **Sybils:** one operator running 3 hotkeys earns the same per hotkey as a solo miner (difference +1.0 points [-1.9, +3.9], 15 seeds).
- **Collusion:** two hotkeys pooling samples gain nothing (+0.004 [-0.039, +0.048] skill, 5 seeds).
- Brackets are 95% confidence intervals over 10 independent 50-epoch seeds.
<!-- litmus:end sim-robustness -->

![Simulated weight share by miner](results/2026-11-30_sim_bank_main_s1_weights.png)

Paced repetition roughly ties the reference method. We treat it as a legitimate competing
auditing method, which is the competition the subnet exists to reward, not as an exploit.

Every number in this README is generated from `results/` and checked by the test suite
(`python scripts/readme_numbers.py --check`), so the README can't drift from the data.

## Live on testnet
*Pending.* Before the live run, we committed a prediction for the exact testnet line-up (three
honest miners, one naive repeater, one lazy miner), so the live result is compared with a
forecast that couldn't be tuned to it:

<!-- litmus:begin prediction -->
Predicted weight per hotkey over the last 20 epochs: honest 33.0%, naive repeater 1.1%, lazy 0.0%; every honest miner above both gamers in 10 of 10 seeds.
<!-- litmus:end prediction -->

Source: [`results/2026-11-30_testnet_prediction.json`](results/2026-11-30_testnet_prediction.json).
The NetUID, live incentive by miner and the comparison go here after the 72-hour run.

## Try it yourself (no wallet, GPU or test TAO needed)
**1. One full validator ↔ miner epoch in Docker (a few minutes).** A validator, its decoy farm
and gateway, three honest miners, a naive repeater and a lazy miner, all on signed HTTP, with the
chain stubbed and a stand-in model engine.
```bash
docker compose up --build --abort-on-container-exit --exit-code-from validator
```
Look for `STUB CHAIN: commitment`, then `DRY RUN: would set weights`, then `epoch N done: audited 5`.
The stand-in engine scores nothing real, so skills there are noise.

**2. The incentive simulation (about a minute, Python 3.12).**
```bash
bash scripts/setup_cloud.sh && source .venv/bin/activate
```
```bash
python scripts/run_sim.py --world synthetic --epochs 50 --tag try
```
The real-model world (`--world bank`) needs sample banks that take a few hours to rebuild
(see the handover notes in [`docs/PROGRESS.md`](docs/PROGRESS.md)).

**3. The tests.**
```bash
pytest -q -m "not llm"
```

## Verify it yourself
Nothing here asks to be taken on trust:
- **A validator's epoch, against the chain.** The commitment the chain held just before the
  randomness block, when it landed, the block hash, the full re-derivation of every assignment,
  and the timelock reveal:
  ```bash
  python scripts/verify_epoch.py --netuid NETUID --validator VALIDATOR_HOTKEY --epoch EPOCH
  ```
- **Every number.** Each figure in `results/` comes from a script in `scripts/`; simulation
  runs save their full configuration and seed next to their results.
- **Fair scoring.** `tests/test_scoring.py` reproduces the worked example in spec §5.3.

## Built on Bittensor v11
| v11 feature | Used for | Where |
|---|---|---|
| `bt.http_auth` (btauth/1) | Signed requests and responses in both directions, instead of Axon/Dendrite | `litmus/chain/auth.py` |
| `SetChannelCommitment` | The validator's per-epoch commitment, read back and checked after inclusion | `litmus/chain/client.py` |
| drand-timelocked commitments | The chain itself reveals each epoch's secret, so it can't be withheld | `litmus/chain/client.py` |
| `SetWeights` | Commit-reveal weights, with the subnet's `weights_version` | `litmus/chain/client.py` |
| `ServeAxon` | Publishing validator and miner addresses | `scripts/deploy/chain_setup.py` |
| `metagraph.fetch` | Miner discovery, validator permits, subnet owner | `litmus/chain/client.py` |
| Historical state reads | Checking the commitment at the randomness block | `litmus/chain/evidence.py` |

Only `litmus/chain/` imports Bittensor: the decoys, scoring and simulator run with no chain at all.

## How it's built
| Part | What it does | Where |
|---|---|---|
| Decoy farm | OpenAI-compatible decoys; secret per-task substitutes built on CPU each epoch | `litmus/decoys/` |
| Gateway | Opaque per-miner URLs, budgets, request rewriting, response normalisation | `litmus/gateway/` |
| Validator | Commit, schedule, audit, score, reveal, set weights | `litmus/validator/`, `litmus/apps/validator.py` |
| Miner | Signed audit service and the shipped likelihood-test auditor | `litmus/miner/`, `litmus/apps/miner.py` |
| Scoring | Own-baseline log-loss skill, smoothing, linear weights | `litmus/scoring/` |
| Simulator | Multi-epoch runs over real-model sample banks, with adversarial miners | `litmus/sim/`, `scripts/run_sim.py` |
| Deployment | One-VPS install, wallets, subnet setup, services, health check, export | `scripts/deploy/` |

Python 3.12, FastAPI, httpx, llama-cpp-python (CPU), numpy, SQLite. Everything runs on CPU.

## Status
**Working now:** the full mechanism; validator and miner over signed HTTP; one-command
verification; the trust API for real endpoints (`GET /trust`, with 95% intervals, measurement
dates and deliberately conservative statements); Docker and local end-to-end
runs; every testnet step checked with btcli dry runs against live testnet.

**Outstanding:** the 72-hour testnet run and its comparison with the prediction; the demo video.

**Real APIs, during the live run:** two endpoints hosted on Hugging Face's infrastructure, one
serving the genuine model and one a cheaper 4-bit swap, join the run as ordinary audited
endpoints. Which is which is sealed on chain before the run and revealed after it, so the
network's verdicts can be checked against a known answer ([`docs/FIELD_TEST.md`](docs/FIELD_TEST.md)).
After the run, a pilot applies the same test to commercial providers of a larger model.

**Mainnet roadmap:** continuous audits of the commercial market. No paid provider serves the
small model our CPU decoys use (Hugging Face's provider registry lists none for
Qwen2.5-0.5B-Instruct, checked 2026-12-01), so that needs a claimed model providers sell (about
7–9B and up) and GPU-hosted decoys, paid for by the subnet's emissions.

## Limitations
- What is tested today: one user message per request, up to 32 output tokens, at a fixed minimum
  temperature, with no tools, no streaming and no earlier conversation turns. A "consistent"
  verdict says nothing about tool calls, long conversations or long answers.
- Mixing a cheap model into only 10% of requests is near-undetectable at a CPU-sized budget.
- Decoys run on CPU next to the gateway. Real GPU-served providers differ in content and speed,
  so on mainnet decoys should sit behind varied, realistic front ends.
- Memorising decoys across epochs is ruled out by design (fresh secret substitutes and tokens
  every epoch), not by simulation.
- On testnet there is a single validator, so penalties for a validator that skips epochs need
  more validators to mean anything.

## What this is not
- **Not an accusation engine.** Results on real endpoints are statistical statements ("inconsistent
  with the reference model"), never claims that a provider cheats.
- **Not proof-of-inference for its own miners.** Subnets such as SN53 (engy), SN96 (Verathos) and
  SN2 (Dani Labs) verify their own miners' work; SN28 (gm) attests its own gateway but trusts the
  upstream model. Litmus audits third-party APIs from the outside.
- **Not cryptocurrency mining.** Bittensor calls the participants "miners"; here they run a
  small AI model on CPU and send web requests. There is no proof-of-work.

## Documentation
| Read this | For |
|---|---|
| [`docs/MECHANISM.md`](docs/MECHANISM.md) | the incentive mechanism in five minutes, with the evidence |
| [`docs/MINING.md`](docs/MINING.md) | running a miner, or writing your own auditor |
| [`docs/PITCH.md`](docs/PITCH.md) | problem, market, customers, competition, risks, go-to-market |
| [`docs/research/2026-12-04_demand.md`](docs/research/2026-12-04_demand.md) | demand research, every source checked, counter-evidence included |
| [`docs/FIELD_TEST.md`](docs/FIELD_TEST.md) | the sealed real-API field test |
| [`docs/02_mechanism_spec.md`](docs/02_mechanism_spec.md) | the full specification and attack checklist |
| [`docs/03_architecture.md`](docs/03_architecture.md) | components and data flow |
| [`scripts/deploy/README.md`](scripts/deploy/README.md) | running the whole subnet on one VPS |

## Originality
Built entirely during the hackathon, starting 2026-11-30. No pre-existing code. Third-party
libraries are listed in `pyproject.toml`. The audit methods build on published research,
cited in [spec §10](docs/02_mechanism_spec.md).

## License
MIT. See [`LICENSE`](LICENSE). Model weights are downloaded separately by
`scripts/fetch_models.sh` and remain under their own licenses (see each model card).
