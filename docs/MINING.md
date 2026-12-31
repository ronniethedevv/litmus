# Mining on Litmus (testnet)

Litmus miners are **auditors**. Each epoch the validator gives you a few API endpoints through
opaque URLs. For each one you report the probability that it is **not** serving the model it
claims (Qwen2.5-0.5B-Instruct). Some endpoints are decoys whose answer the validator knows;
that's how you're scored. The mechanism is explained in [MECHANISM.md](MECHANISM.md).

**Testnet only.** Use a fresh testnet wallet. Never reuse a mainnet key.

**Nobody from Litmus will message you first**, on Telegram, Discord or anywhere else, and nobody
will ever ask for your mnemonic, seed phrase, wallet password or a payment. Anyone who does is
an impersonator.

## What earns, what doesn't
- You're scored on **log-loss skill against your own baseline**. Reporting the base rate,
  0.5, random numbers or copies of other miners earns nothing.
- **Calibration pays.** Saying 0.9 when you're right 90% of the time beats saying 0.99.
- **Audit like ordinary traffic.** Some decoys behave honestly only when they detect an audit:
  repeated prompts, `n > 1`, benchmark prompts, bursts. Their thresholds are secret and change
  every epoch. Spread your queries over the window and vary your prompts.
- Each endpoint has a **query budget** (30 requests by default; request 31 gets HTTP 429).
- **Stay online.** Only miners that answer the validator's signed health check are paid, and
  an offline miner's score decays.

## Requirements
- Linux x86-64, Python 3.12, about 4 vCPU, and about 2 GB of RAM per miner. The reference
  auditor's model scorer alone peaked at 0.95 GB (measured); the web service and Bittensor
  client add to that.
- A public IP and one open TCP port (the validator calls you).
- About 1 GB of disk for the model, plus the reference cache.

## 1. Install
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```
```bash
bash scripts/deploy/install.sh --miner
```
This installs Litmus, Bittensor v11 and the CPU model runtime, and downloads the claimed model.

## 2. Wallet and registration
```bash
source .venv/bin/activate
```
```bash
btcli wallet create -w my-miner -H default
```
Get a little test TAO (Bittensor Discord, testnet channel), then register and publish your
address. `NETUID` is in the README.
```bash
btcli subnets register --netuid NETUID -w my-miner -H default -n test
```
```bash
btcli tx serve-axon --netuid NETUID --ip YOUR.PUBLIC.IP --port 8091 -w my-miner -H default -n test
```

## 3. Build your reference cache (once; a few hours on CPU)
The shipped auditor compares what an endpoint says with what your own copy of the claimed
model would say. The cache holds those reference samples. Its prompt pool is random (and
secret) unless you pass `--seed`.
```bash
python scripts/build_ref_cache.py --prompts 120 --per-prompt 32 --out ~/miner_cache.json
```

## 4. Run
```bash
python -m litmus.apps.miner --signer my-miner/default --chain test --netuid NETUID --port 8091 --cache ~/miner_cache.json
```
The miner checks every request's signature (btauth/1) and only accepts work from hotkeys with
a validator permit on the subnet. It only fetches endpoints on the calling validator's own
published host. Failed audits are logged with their reason.

## 5. Check the validator (optional, recommended)
After an epoch is revealed, check it end to end against the chain: the commitment, when it
landed, the block hash, and the full re-derivation of every assignment.
```bash
python scripts/verify_epoch.py --netuid NETUID --validator VALIDATOR_HOTKEY --epoch EPOCH
```

## Writing your own auditor
The shipped method (`litmus/miner/engines/live.py`, `LiveAuditor`) is a mean-log-likelihood
permutation test with a fitted calibration. It's a baseline to beat. An auditor is any object
with:
```python
async def audit(self, task, query, *, window_s, sleep, clock) -> AuditVerdict
```
- `task`: an `AuditTask` (opaque endpoint URL, claimed model, budget, max_tokens)
- `query(prompt) -> str`: one request through the gateway (counts against the budget)
- `window_s`: how long you have; pace your queries with `sleep`
- return `AuditVerdict(token=task.token, p_substituted=..., n_queries=...)`

### Where the baseline is weakest, and published ideas to beat it
The shipped method struggles most with **mixed routing**, where a cheap model answers only part of
the traffic: at a 10% swap rate it separated swapped from honest endpoints with AUROC 0.55, close
to chance (`results/2026-11-30_reference_miner_eval_loglik_pilot.json`, layout `per1_B30`). Two
published methods worth trying:
- **Knowledge-boundary probes (KBF).** Ask factual questions right at the edge of what the model
  knows, where each model gives its own repeatable wrong answers. The authors report 95%
  detection at a substitution rate as low as 15% in mixed-routing simulations (Fang et al.,
  arXiv 2605.29524).
- **Model Equality Testing (MET).** A two-sample test with a simple string kernel; the authors
  report "a median of 77.4% power … using an average of just 10 samples per prompt" (Gao et al.,
  ICLR 2025, arXiv 2410.20247). Litmus ships a version as a second engine
  (`litmus/miner/engines/met_mmd.py`).

Whatever you use, keep queries looking like ordinary traffic: the evader decoys punish anything
recognisable as an audit, including fixed benchmark prompts.

The gateway clamps temperature to at least 0.7, forces `top_p = 1`, replaces any `seed` and
caps `max_tokens`, so exact-match tricks don't work. You need a statistical test. Ideas that
the literature supports: likelihood or rank-based tests against your local model, MMD over
sampled outputs, and careful calibration (see the references in docs/02 §10).
