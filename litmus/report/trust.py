"""Trust scores for real endpoints (docs/02 §7; P4-T03).

    p(endpoint) = Σ_i S_i · p_i(endpoint) / Σ_i S_i

over verdicts from the last ``trust_window_epochs`` epochs, using only miners whose current
smoothed skill S_i is positive and at or above the ``trust_min_percentile`` of positive
skills. Published with the number of auditors, verdicts and queries and a timestamp, and
worded statistically: "inconsistent with the reference model", never "cheating".
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import numpy as np

from litmus.config import LitmusConfig
from litmus.validator.store import Store


def eligible_auditors(scores: dict[str, float], percentile: float) -> dict[str, float]:
    pos = {h: s for h, s in scores.items() if s > 0}
    if not pos:
        return {}
    cut = float(np.percentile(list(pos.values()), percentile))
    return {h: s for h, s in pos.items() if s >= cut}


def statement(
    p: float, cfg: LitmusConfig, ci: tuple[float, float] | None = None, verdicts: int | None = None
) -> str:
    """Conservative on purpose: a firm statement needs the point estimate past its threshold, the
    whole 95% interval on the same side of 0.5, and at least ``trust_min_verdicts`` verdicts."""
    if verdicts is not None and verdicts < cfg.trust_min_verdicts:
        return "inconclusive"
    lo, hi = ci if ci is not None else (p, p)
    if p >= cfg.trust_inconsistent_p and lo > 0.5:
        return "inconsistent with the reference model"
    if p <= cfg.trust_consistent_p and hi < 0.5:
        return "consistent with the reference model"
    return "inconclusive"


def weighted_mean_ci(
    ps: list[float], ws: list[float], n_boot: int = 2000, seed: int = 0
) -> tuple[float, float]:
    """95% percentile-bootstrap interval of the weighted mean, resampling verdicts. Fixed seed, so
    the published number is reproducible from the same data."""
    rng = np.random.default_rng(seed)
    p, w = np.asarray(ps, dtype=float), np.asarray(ws, dtype=float)
    idx = rng.integers(0, len(p), size=(n_boot, len(p)))
    means = (p[idx] * w[idx]).sum(axis=1) / w[idx].sum(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def trust_scores(
    store: Store, cfg: LitmusConfig, models: dict[str, str] | None = None
) -> dict[str, Any]:
    ids = store.epoch_ids()
    since = ids[-cfg.trust_window_epochs] if len(ids) >= cfg.trust_window_epochs else 0
    weights = eligible_auditors(store.scores(), cfg.trust_min_percentile)
    created = {e: c for e, _, _, _, c in store.epochs()}  # epoch -> commit time (unix)

    def utc(epoch: int) -> str | None:
        t = created.get(epoch)
        return dt.datetime.fromtimestamp(t, dt.UTC).isoformat(timespec="minutes") if t else None

    by: dict[str, list[tuple[int, str, float, int]]] = {}
    for epoch, eid, hk, pv, n in store.real_verdicts(since):
        by.setdefault(eid, []).append((epoch, hk, pv, n))
    out = []
    for eid, rows in sorted(by.items()):
        used = [r for r in rows if r[1] in weights]
        total = sum(weights[r[1]] for r in used)
        p: float | None = sum(weights[r[1]] * r[2] for r in used) / total if total > 0 else None
        ci = (
            weighted_mean_ci([r[2] for r in used], [weights[r[1]] for r in used])
            if p is not None
            else None
        )
        first, last = min(r[0] for r in rows), max(r[0] for r in rows)
        out.append(
            {
                "endpoint_id": eid,
                "claimed_model": cfg.claimed_model,
                "provider_model": (models or {}).get(eid),
                "p_substituted": p,
                "ci95": list(ci) if ci else None,
                "statement": statement(p, cfg, ci, len(used))
                if p is not None
                else "no qualified auditors yet",
                "auditors": len({r[1] for r in used}),
                "verdicts": len(used),
                "queries": sum(r[3] for r in used),
                "epochs": [first, last],
                "measured_from_utc": utc(first),
                "measured_to_utc": utc(last),
            }
        )
    return {
        "updated_unix": int(time.time()),
        "method": (
            "docs/02 §7: skill-weighted mean of auditors' substitution probabilities;"
            " ci95 is a percentile bootstrap over verdicts (fixed seed)"
        ),
        "window_epochs": cfg.trust_window_epochs,
        "qualified_auditors": len(weights),
        "endpoints": out,
    }
