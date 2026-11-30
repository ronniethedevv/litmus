# 03 — Architecture

## Design principle
**Core logic has no chain dependency.** The decoys, gateway, scoring and simulator run on a laptop or in CI with no blockchain. The only package that imports `bittensor` is `litmus/chain/`. That keeps us shipping even if testnet or the v11 SDK causes trouble.

## Repo layout
```
litmus/
  config.py            # pydantic-settings; every tunable from spec §9
  protocol/            # pydantic models: AuditTask, AuditVerdict, EpochSchedule, Commitment
  decoys/
    server.py          # FastAPI, OpenAI-compatible /v1/chat/completions + /v1/completions
    variants.py        # honest, quantized, perturbed, other_family, mixed, evader, latency_masked
    substitutes.py     # per-epoch secret substitutes (custom quant mix, perturbation/LoRA) from the epoch seed
    evader.py          # audit-likeness detector (spec §2.3)
    models.py          # GGUF loading via llama-cpp-python; model registry
  gateway/
    router.py          # opaque token → decoy or real upstream; per-token budget (429)
    normalize.py       # strip and normalise headers/ids; recompute usage with the claimed tokenizer
  miner/
    server.py          # FastAPI: POST /audit (btauth/1-verified), returns verdicts
    engines/
      met_mmd.py       # reference auditor (Hamming-kernel MMD two-sample test)
      calibrate.py     # statistic → p_substituted
      prompts.py       # diverse prompt pool + pacing
      ref_cache.py     # precomputed, cached reference samples from the local claimed model
    adversarial/       # lazy, random, copier, naive_repeat, timing_only
  validator/
    loop.py            # per-epoch: schedule → commit → dispatch → collect → score → reveal → set_weights
    assign.py          # per-miner assignments, opaque tokens
    store.py           # SQLite: epochs, tasks, verdicts, scores, commitments
  scoring/
    skill.py           # pure functions: clip, logloss, baseline, skill, EMA, weights
  chain/               # ONLY place that imports bittensor (v11)
    client.py          # subtensor connection, metagraph, set_weights, ServeAxon
    auth.py            # bt.http_auth sign/verify wrappers (btauth/1)
  sim/
    run.py             # offline epochs with N simulated miners → results/*.csv + plots
  web/
    leaderboard.py     # static HTML from the store (miner scores + real-endpoint trust)
scripts/
  setup_cloud.sh       # Claude Code cloud environment setup (deps only, fast)
  fetch_models.sh      # downloads GGUFs into ./models (not committed)
  localnet/            # notes and scripts for the local chain, if we use it
  deploy/              # VPS: docker-compose or systemd units, wallet setup, testnet registration
results/               # committed outputs (CSV, PNG, JSON) that back every claim
tests/
docs/
```

## Data flow per epoch (validator)
1. `assign.py` samples π, picks K decoys per miner, and mints opaque tokens.
2. Write `EpochSchedule`; compute the `Commitment` hash and publish it (a JSON endpoint and the log).
3. Dispatch an `AuditTask` to each miner's published endpoint. The HTTP POST is signed with the validator's hotkey (btauth/1). The miner checks the signature and that the caller holds a validator permit.
4. Miners query `gateway/e/<token>/v1/...` until their budget runs out or they're done.
5. Miners return `AuditVerdict`s, signed with their own hotkey.
6. After the deadline: `scoring/skill.py` computes skill, then EMA, then weights.
7. Reveal the schedule and salt. `chain/client.py` calls `set_weights` (with commit-reveal if enabled).
8. `web/leaderboard.py` regenerates the page.

## Models (CPU)
- Claimed model: **Qwen2.5-0.5B-Instruct, Q8_0 GGUF** (official Qwen GGUF repo on Hugging Face; confirm the exact filename in Phase 0). The only public reference.
- Substitutes are **secret and regenerated every epoch** (docs/02 §2.1, D1): a custom quant mix of the claimed model (llama-quantize tensor-type overrides), a seeded weight perturbation or random LoRA adapter, and optionally a similar-size model from another family. `decoys/substitutes.py` builds them from the epoch seed.
- Honest decoys and substitutes run with per-epoch seeded serving settings (threads, batch, context).
- Miners keep their own local copy of the claimed model and precompute and cache reference samples.

## Hosting
- **Development:** Claude Code cloud session. Unit tests and short simulations only, on small models.
- **Testnet demo:** one CPU VPS, about 8 vCPU and 16 GB RAM (to be confirmed in Phase 3), running in docker-compose:
  - the validator, decoy farm and gateway
  - five miners: three honest-method variants and two adversarial
  The gateway URL must be publicly reachable from the miners; on one box, localhost is fine. Each miner publishes its endpoint with `bt.ServeAxon`.
- If one VPS is too slow, split it: the decoys and validator on one box, the miners on a second.

## Security basics
- Every validator↔miner call is btauth/1-signed in both directions, with nonce and replay protection and a caller policy based on the metagraph (registered, plus a validator permit for /audit).
- Rate limits on the miner and gateway servers.
- Secrets only in `.env` (keep `.env.example` in the repo). Wallets live on the VPS only.
