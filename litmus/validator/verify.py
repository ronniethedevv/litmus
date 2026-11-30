"""Verify a reveal against its commitment and recompute a miner's own score (P1-T10).

Checks, each reported separately:
1. ``h_seed``: sha256(epoch || seed || salt) equals the committed hash, same epoch and block
2. ``miners``: the revealed responsive set hashes to the committed ``miners_hash`` (D20)
   ``config``: your mechanism parameters hash to the committed ``config_hash`` (D20)
3. ``block_hash``: the schedule used the real hash of the randomness block (from the chain)
4. ``derivation``: re-deriving the schedule from (seed, block hash, miners, config) reproduces
   the revealed schedule exactly, so no label, variant or assignment was edited after the fact
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from litmus.config import LitmusConfig
from litmus.protocol import Commitment, Reveal, miners_hash
from litmus.scoring import probs_with_missing, raw_skill
from litmus.validator.assign import build_schedule


@dataclass
class VerifyReport:
    checks: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


def verify_reveal(
    commitment: Commitment, reveal: Reveal, *, chain_block_hash: str, cfg: LitmusConfig
) -> VerifyReport:
    rep = VerifyReport()
    rep.checks["h_seed"] = reveal.matches(commitment)
    rep.checks["miners"] = miners_hash(list(reveal.responsive_miners)) == commitment.miners_hash
    rep.checks["config"] = cfg.mechanism_hash() == commitment.config_hash
    if not rep.checks["config"]:
        rep.notes.append("your mechanism parameters differ from the validator's committed ones")
    rep.checks["block_hash"] = reveal.schedule.randomness_block_hash == chain_block_hash
    try:
        derived = build_schedule(
            epoch=reveal.epoch,
            seed=bytes.fromhex(reveal.seed),
            randomness_block=commitment.randomness_block,
            block_hash=chain_block_hash,
            responsive_miners=reveal.responsive_miners,
            cfg=cfg,
        )
        rep.checks["derivation"] = derived.canonical_json() == reveal.schedule.canonical_json()
    except ValueError as e:  # malformed reveal
        rep.checks["derivation"] = False
        rep.notes.append(f"derivation failed: {e}")
    return rep


def own_skill(
    reveal: Reveal, hotkey: str, verdicts: Mapping[str, float], cfg: LitmusConfig
) -> float | None:
    """The miner's raw skill for this epoch from its own verdicts (None if not audited)."""
    entries = [e for e in reveal.schedule.entries_for(hotkey) if not e.real_endpoint]
    if not entries:
        return None
    toks = [e.token for e in entries]
    labels = [int(e.label or 0) for e in entries]
    probs = probs_with_missing(toks, verdicts, cfg.missing_p)
    return raw_skill(labels, probs, cfg.clip_lo, cfg.clip_hi)
