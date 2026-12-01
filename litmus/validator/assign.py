"""Per-epoch assignments derived from committed randomness (docs/02 §3; D10-D12, D15).

Everything random about an epoch (pi, labels, variants, mixed p, latency masking, per-task
LoRA seeds, the quant-mix recipe, the audited-miner subset and the opaque tokens) is derived
from ``HMAC-SHA256(seed, block_hash || label)``. The seed is committed before the randomness
block exists (D11), so the validator can't grind outcomes, and after the reveal anyone can
recompute the whole schedule with ``build_schedule``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import random
from collections.abc import Sequence

from litmus.config import LitmusConfig
from litmus.decoys.substitutes import derive_quant_mix
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant


def prf(seed: bytes, block_hash: str, label: str) -> bytes:
    return hmac.new(seed, f"{block_hash}|{label}".encode(), hashlib.sha256).digest()


def prf_rng(seed: bytes, block_hash: str, label: str) -> random.Random:
    return random.Random(int.from_bytes(prf(seed, block_hash, label), "big"))


def _token(seed: bytes, block_hash: str, epoch: int, miner: str, k: int) -> str:
    raw = prf(seed, block_hash, f"token|{epoch}|{miner}|{k}")[:24]
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def build_schedule(
    *,
    epoch: int,
    seed: bytes,
    randomness_block: int,
    block_hash: str,
    responsive_miners: Sequence[str],
    cfg: LitmusConfig,
    real_endpoint_ids: Sequence[str] = (),
) -> EpochSchedule:
    """Deterministic in (epoch, seed, block hash, miner set, config, real-endpoint pool).

    Real endpoints (§2.2, unscored) come from their own PRF stream, so the decoy part of the
    schedule is identical with or without them."""
    rng = prf_rng(seed, block_hash, f"epoch|{epoch}")
    miners = sorted(set(responsive_miners))
    audited = sorted(rng.sample(miners, min(cfg.n_max_audited, len(miners))))  # D12
    pi = rng.uniform(cfg.pi_min, cfg.pi_max)
    mix = cfg.effective_variant_mix()
    names, weights = list(mix), list(mix.values())
    quant_base, quant_rules = derive_quant_mix(
        int.from_bytes(prf(seed, block_hash, f"quantmix|{epoch}")[:8], "big"),
        cfg.quant_mix_bases,
    )
    entries: list[ScheduleEntry] = []
    for miner in audited:
        mrng = prf_rng(seed, block_hash, f"miner|{epoch}|{miner}")
        for k in range(cfg.k_decoys):
            token = _token(seed, block_hash, epoch, miner, k)
            if mrng.random() >= pi:
                entries.append(
                    ScheduleEntry(token=token, miner_hotkey=miner, variant=Variant.HONEST)
                )
                continue
            variant = Variant(mrng.choices(names, weights)[0])
            entries.append(
                ScheduleEntry(
                    token=token,
                    miner_hotkey=miner,
                    variant=variant,
                    mixed_p=mrng.choice(cfg.mixed_p) if variant is Variant.MIXED else None,
                    latency_masked=mrng.random() < cfg.latency_masked_share,
                    lora_seed=mrng.randrange(2**31),
                )
            )
    pool = sorted(set(real_endpoint_ids))
    for miner in audited if pool else ():
        rrng = prf_rng(seed, block_hash, f"real|{epoch}|{miner}")
        m = rrng.randint(min(cfg.m_real_min, len(pool)), min(cfg.m_real_max, len(pool)))
        for j, eid in enumerate(rrng.sample(pool, m)):
            entries.append(
                ScheduleEntry(
                    token=_token(seed, block_hash, epoch, miner, cfg.k_decoys + j),
                    miner_hotkey=miner,
                    real_endpoint=True,
                    real_endpoint_id=eid,
                )
            )
    erng = prf_rng(seed, block_hash, f"evader|{epoch}")  # D23
    lo_w, hi_w = cfg.evader_window_s_range
    lo_b, hi_b = cfg.evader_burst_factor_range
    return EpochSchedule(
        epoch=epoch,
        evader_repeat_r=erng.choice(cfg.evader_repeat_r_choices),
        evader_window_s=erng.randint(lo_w, hi_w),
        evader_burst_factor=round(erng.uniform(lo_b, hi_b), 4),
        randomness_block=randomness_block,
        randomness_block_hash=block_hash,
        pi=pi,
        audited_miners=tuple(audited),
        honest_flash_attn=rng.random() < 0.5,  # D9: toggled per epoch
        quant_mix_base=quant_base,
        quant_mix_rules=quant_rules,
        real_endpoint_ids=tuple(pool),
        entries=tuple(entries),
    )
