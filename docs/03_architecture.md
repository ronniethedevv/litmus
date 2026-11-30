# 03 — Architecture

## Design principle
**Core logic has no chain dependency.** The decoys, gateway, scoring and simulator run on a laptop or in CI with no blockchain. The only package that imports `bittensor` is `litmus/chain/`. That keeps us shipping even if testnet or the v11 SDK causes trouble.

## Repo layout
Status: ✅ built, 🟡 partial, ⬜ planned.
```
litmus/
  config.py              ✅ every tunable from spec §9 (pydantic-settings, LITMUS_ env prefix)
  protocol/models.py     ✅ AuditTask/Batch, AuditVerdict/Batch, ScheduleEntry, EpochSchedule, Commitment, Reveal
  scoring/skill.py       ✅ clip, log loss, own-share baseline (D2/D14), raw skill, EMA (D3), weights
  decoys/
    engine.py            ✅ Engine seam: LlamaEngine (per-task LoRA hot-swap) / FakeEngine
    substitutes.py       ✅ secret quant mixes (Q4_0/Q3_K_M + overrides) and random LoRAs (D1, D10, D15)
    variants.py          ✅ routing: honest (zero-LoRA path), perturbed, quantized, other_family, mixed, evader
    evader.py            ✅ §2.3 audit-likeness detector
    latency.py           ✅ online honest latency profile + masking
    server.py            ✅ OpenAI-compatible decoy server (DecoyFarm)
  gateway/
    router.py            ✅ opaque tokens, budget/429, D9 sampling floor + secret seeds, prompt cap, fair queuing
    normalize.py         ✅ rebuild responses from choice text only; fixed error bodies
    tokens.py            ✅ claimed-model tokenizer (vocab-only)
  miner/
    engines/rut.py       ✅ Rank-based Uniformity Test (D18; exact finite-m ranks)
    engines/loglik.py    ✅ local scorer (log-likelihood, log-rank) + permutation test
    engines/met_mmd.py   ✅ Hamming-MMD (optional second engine)
    engines/calibrate.py ✅ logistic calibration, AUROC
    engines/prompts.py   ✅ stealthy prompt pool + pacing
    engines/ref_cache.py ✅ precomputed reference samples
    engines/auditor.py   🟡 live auditor (MMD-based; switch to RUT when wiring the miner server, P2-T02)
    adversarial/         ✅ RutAuditor, Lazy, RandomMiner, Copier, NaiveRepeat, TimingOnly
    server.py            ⬜ P2-T02
  validator/
    assign.py            ✅ HMAC(seed, block hash)-derived schedules, audited subset (D11, D12)
    loop.py, store.py    ⬜ P2-T03
  sim/
    env.py               ✅ simulated endpoints (BankWorld: real-model scores; SyntheticWorld: tests)
    run.py, plots.py     ✅ multi-epoch simulator, CSV/JSON/PNG
    leak.py              ✅ metadata leak test
  chain/                 ⬜ the ONLY place that imports bittensor (P2)
  web/                   ⬜ leaderboard (P4)
scripts/                 setup, model fetch, every measurement/eval script behind results/ (see PROGRESS Handover)
results/                 committed outputs backing every number
tests/                   pytest; `-m "not llm"` skips the real-model tests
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
- Claimed model: **Qwen2.5-0.5B-Instruct, Q8_0 GGUF** (`qwen2.5-0.5b-instruct-q8_0.gguf`, official Qwen GGUF repo). The only public reference.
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
