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
from litmus.protocol import (
    Commitment,
    Reveal,
    VerdictBatch,
    compute_h_seed,
    miners_hash,
    verdict_batch_hash,
)
from litmus.scoring import probs_with_missing, raw_skill
from litmus.validator.assign import build_schedule
from litmus.validator.commit import randomness_block_for, secret_from_payload


@dataclass
class VerifyReport:
    checks: dict[str, bool] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(self.checks.values())


def verify_reveal(
    commitment: Commitment,
    reveal: Reveal,
    *,
    chain_block_hash: str,
    cfg: LitmusConfig,
    epoch_start_block: int | None = None,
    commit_inclusion_block: int | None = None,
) -> VerifyReport:
    """``epoch_start_block`` and ``commit_inclusion_block`` come from the chain (D24); when
    given, the randomness-block rule and commit-before-randomness are checked too."""
    rep = VerifyReport()
    rep.checks["h_seed"] = reveal.matches(commitment)
    if epoch_start_block is not None:
        rep.checks["randomness_block_rule"] = commitment.randomness_block == randomness_block_for(
            epoch_start_block, cfg
        )
    if commit_inclusion_block is not None:
        rep.checks["committed_before_randomness"] = (
            commit_inclusion_block < commitment.randomness_block
        )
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
            real_endpoint_ids=reveal.schedule.real_endpoint_ids,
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


def receipt_ok(reveal: Reveal, my_batch: VerdictBatch) -> bool:
    """D24: the validator scored exactly the verdict batch this miner delivered."""
    return reveal.verdict_hashes.get(my_batch.miner_hotkey) == verdict_batch_hash(my_batch)


def timelocked_secret_ok(commitment: Commitment, payload: str) -> bool:
    """D28: the chain-revealed timelock payload opens this epoch's H_seed commitment."""
    try:
        epoch, secret = secret_from_payload(payload)
    except (ValueError, KeyError, TypeError):
        return False
    return epoch == commitment.epoch and (
        compute_h_seed(epoch, secret.seed, secret.salt) == commitment.h_seed
    )
