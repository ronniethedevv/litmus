# Litmus

**Paid AI APIs can quietly serve a cheaper model than the one you pay for, and you can't see inside them. Litmus is a Bittensor v11 subnet of independent auditors that catch them.**

Built for the 2026 Bittensor Global Hackathon, **Track 1 (Build a Subnet)**. Bittensor v11 features in use:
- `bt.http_auth` (btauth/1) signed HTTP in both directions, instead of Axon/Dendrite
- `bt.ServeAxon` endpoint publishing
- `SetChannelCommitment` on-chain commitments for verifiable epoch randomness
- `SetWeights` with timelock commit-reveal
- drand-timelocked channel commitments, so the chain itself reveals each epoch's secret (D28; switched on after the first testnet run)

Testnet NetUID: *pending* (Phase 3).

---

## How to test (no wallet, no GPU, no test TAO needed)

**1. Watch one full validator ↔ miner epoch in Docker (about 5 minutes).**
It runs a validator, its decoy farm and gateway, 3 honest miners, a naive-repeat miner and a lazy miner, all on signed HTTP. The chain is stubbed, it uses public dev keys, and a stand-in model engine keeps it fast.
```bash
docker compose up --build --abort-on-container-exit --exit-code-from validator
```
Look for `STUB CHAIN: commitment ...`, then `DRY RUN: would set weights {...}`, then `epoch N done: audited 5` (N is the stub chain's epoch start block). The stand-in engine scores nothing real, so every skill there is noise and the weight goes to the owner (D26).

**2. Run the incentive simulation (about 1 minute, Python 3.12).**
```bash
bash scripts/setup_cloud.sh && source .venv/bin/activate
python scripts/run_sim.py --world synthetic --epochs 50 --tag try
```
This writes per-epoch CSVs, a summary and two plots to `results/`. The real-model world (`--world bank`) needs the sample banks, which take a few hours to rebuild: see `docs/PROGRESS.md` → Handover.

**3. Run the tests.**
```bash
pytest -q -m "not llm"      # fast suite
pytest -q                   # also the real-model tests (scripts/fetch_models.sh first)
```

**4. Mine on testnet** (NetUID in Phase 3): follow [`docs/MINING.md`](docs/MINING.md). Test TAO comes from the Bittensor Discord testnet channel; every btcli step is also in [`scripts/deploy/COMMANDS.md`](scripts/deploy/COMMANDS.md).

---

## How it works (one minute)
- The **validator runs decoy endpoints** that look like a normal OpenAI-compatible API. It secretly decides which decoys cheat and how: a quantized model, a fine-tune-like perturbation, partial routing, or cheating only when not watched. So it always knows the right answer.
- **Miners audit** their assigned endpoints through opaque per-miner URLs, with a query budget, and report the probability that each endpoint is substituted.
- **Scoring** is log-loss skill over a baseline. Pay is linear in skill, so guessing, copying or answering lazily earns nothing.
- Every epoch's randomness is **committed on-chain before it exists** and revealed afterwards, so anyone can check a whole epoch against the chain with one command (`scripts/verify_epoch.py`).

Full mechanism: [`docs/02_mechanism_spec.md`](docs/02_mechanism_spec.md). Section §6.1 gives the evidence for each of 16 attack rows.

## Results so far (SIMULATED)
In 50-epoch simulations over 10 seeds, simulated endpoints answer with **real-model samples** (Qwen2.5-0.5B decoys and secret substitutes). Source: [`results/2026-11-30_sim_aggregate.json`](results/2026-11-30_sim_aggregate.json), write-up in [`results/2026-11-30_sim_README.md`](results/2026-11-30_sim_README.md).

| Miner | Skill per epoch (nats/task) | Weight share per hotkey |
|---|---|---|
| Honest auditor (shipped method) | +0.234 | 23.8% |
| Paced repeated prompts | +0.216 | 21.4% |
| Naive repeated prompts | −0.095 | 0.8% |
| Likelihood + timing hybrid | +0.054 | 6.4% |
| Lazy / random / copier / timing-only | negative | 0% |

![Simulated weight share by miner](results/2026-11-30_sim_bank_main_s1_weights.png)
![Simulated smoothed skill over 50 epochs](results/2026-11-30_sim_bank_main_s1_ema.png)

**Known limits** (also in the spec):
- Mixing in a cheap model on only 10% of requests is near-undetectable at our CPU-sized budget.
- Decoys differ from real GPU-served endpoints in content and speed.
- Memorising decoys across epochs is ruled out by design (fresh secret substitutes every epoch), not by simulation.

## Live on testnet
*Pending (Phase 3).* NetUID, run dates, live incentive by miner and the comparison with the
prediction we committed before the run ([`results/2026-11-30_testnet_prediction.json`](results/2026-11-30_testnet_prediction.json))
go here after the 72-hour run.

## Docs
| Read this | For |
|---|---|
| [`docs/MECHANISM.md`](docs/MECHANISM.md) | the incentive mechanism in five minutes, with the evidence |
| [`docs/MINING.md`](docs/MINING.md) | running a miner, or writing your own auditor |
| [`docs/PITCH.md`](docs/PITCH.md) | problem, customers, go-to-market |
| [`docs/02_mechanism_spec.md`](docs/02_mechanism_spec.md) | the full specification and attack checklist |
| [`scripts/deploy/README.md`](scripts/deploy/README.md) | running the whole subnet on one VPS |

## Repo map
`litmus/` holds the core packages: protocol, scoring, decoys, gateway, miner, validator and sim. `litmus/chain/` is the only package that imports bittensor. `litmus/apps/` holds the validator and miner processes. `scripts/` has every script behind `results/`, and `docs/` has the spec, architecture, roadmap and progress log (decisions D1–D28).

## Pre-existing code disclosure
None. Everything was built during the hackathon, starting 2026-11-30. Third-party libraries are listed in `pyproject.toml`.
