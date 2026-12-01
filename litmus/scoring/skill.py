"""Skill, smoothing and weights (docs/02 §5; decisions D2, D3, D12).

All functions are pure. Defaults come from the caller (``LitmusConfig``), never from globals.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence


def clip(p: float, lo: float, hi: float) -> float:
    """§5.1: p <- min(max(p, lo), hi)."""
    if not 0.0 < lo < hi < 1.0:
        raise ValueError("need 0 < lo < hi < 1")
    return min(max(p, lo), hi)


def _check(labels: Sequence[int], probs: Sequence[float] | None = None) -> None:
    if not labels:
        raise ValueError("need at least one scored task")
    if any(y not in (0, 1) for y in labels):
        raise ValueError("labels must be 0 or 1")
    if probs is not None and len(probs) != len(labels):
        raise ValueError("labels and probs differ in length")


def log_loss(labels: Sequence[int], probs: Sequence[float], lo: float, hi: float) -> float:
    """§5.1: mean binary log loss of clipped reports."""
    _check(labels, probs)
    total = 0.0
    for y, p in zip(labels, probs, strict=True):
        q = clip(p, lo, hi)
        total -= math.log(q) if y == 1 else math.log(1.0 - q)
    return total / len(labels)


def own_share(labels: Sequence[int]) -> float:
    """D2: the miner's own share of substituted tasks among its scored tasks."""
    _check(labels)
    return sum(labels) / len(labels)


def baseline_log_loss(labels: Sequence[int], lo: float, hi: float) -> float:
    """D2, D14 / §5.1: loss of the best clipped constant on the miner's own tasks.

    LL_0 = -[pi ln c + (1 - pi) ln(1 - c)], pi = own share, c = clip(pi).
    """
    pi = own_share(labels)
    c = clip(pi, lo, hi)
    return -(pi * math.log(c) + (1.0 - pi) * math.log(1.0 - c))


def raw_skill(labels: Sequence[int], probs: Sequence[float], lo: float, hi: float) -> float:
    """D3: s = LL_0 - LL (unclipped; may be negative)."""
    return baseline_log_loss(labels, lo, hi) - log_loss(labels, probs, lo, hi)


def probs_with_missing(
    tokens: Sequence[str], reported: Mapping[str, float], missing_p: float
) -> list[float]:
    """§5.1: a missing or late verdict counts as ``missing_p`` (0.5)."""
    return [reported.get(t, missing_p) for t in tokens]


def ema_update(prev: float, s: float, alpha: float) -> float:
    """§5.2 / D3: S <- alpha * s + (1 - alpha) * S."""
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    return alpha * s + (1.0 - alpha) * prev


def update_scores(
    prev: Mapping[str, float],
    epoch_skill: Mapping[str, float],
    alpha: float,
    nonresponsive: Collection[str] = (),
) -> dict[str, float]:
    """Apply one epoch. Audited miners (``epoch_skill``, D12) get an EMA step with their raw
    skill; non-responsive miners get an EMA step with skill 0, so S decays toward 0 (D21);
    responsive miners that weren't audited keep S unchanged. New miners start at S = 0."""
    gone = set(nonresponsive)
    if gone & set(epoch_skill):
        raise ValueError("a miner can't be both audited and non-responsive")
    out = dict(prev)
    for hk, s in epoch_skill.items():
        out[hk] = ema_update(prev.get(hk, 0.0), s, alpha)
    for hk in gone:
        out[hk] = ema_update(prev.get(hk, 0.0), 0.0, alpha)
    return out


def weights(
    scores: Mapping[str, float], responsive: Collection[str], owner: str | None = None
) -> dict[str, float]:
    """§5.2 / D3 / D21: w_i = max(0, S_i) / sum_j max(0, S_j) over responsive miners only.

    D26: if no responsive miner has positive S (cold start, or every miner is gaming), all
    weight goes to the subnet owner's hotkey, so placeholder miners earn nothing. With no
    owner given (simulation), return {} (nobody is paid).
    """
    live_set = set(responsive)
    pos = {hk: max(0.0, s) for hk, s in scores.items() if hk in live_set}
    total = sum(pos.values())
    if total > 0.0:
        return {hk: v / total for hk, v in pos.items()}
    return {owner: 1.0} if owner else {}
