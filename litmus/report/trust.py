"""Trust scores for real endpoints (docs/02 §7; P4-T03).

    p(endpoint) = Σ_i S_i · p_i(endpoint) / Σ_i S_i

over verdicts from the last ``trust_window_epochs`` epochs, using only miners whose current
smoothed skill S_i is positive and at or above the ``trust_min_percentile`` of positive
skills. Published with the number of auditors, verdicts and queries and a timestamp, and
worded statistically: "inconsistent with the reference model", never "cheating".
"""

from __future__ import annotations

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


def statement(p: float, cfg: LitmusConfig) -> str:
    if p >= cfg.trust_inconsistent_p:
        return "inconsistent with the reference model"
    if p <= cfg.trust_consistent_p:
        return "consistent with the reference model"
    return "inconclusive"


def trust_scores(
    store: Store, cfg: LitmusConfig, models: dict[str, str] | None = None
) -> dict[str, Any]:
    ids = store.epoch_ids()
    since = ids[-cfg.trust_window_epochs] if len(ids) >= cfg.trust_window_epochs else 0
    weights = eligible_auditors(store.scores(), cfg.trust_min_percentile)
    by: dict[str, list[tuple[int, str, float, int]]] = {}
    for epoch, eid, hk, pv, n in store.real_verdicts(since):
        by.setdefault(eid, []).append((epoch, hk, pv, n))
    out = []
    for eid, rows in sorted(by.items()):
        used = [r for r in rows if r[1] in weights]
        total = sum(weights[r[1]] for r in used)
        p: float | None = sum(weights[r[1]] * r[2] for r in used) / total if total > 0 else None
        out.append(
            {
                "endpoint_id": eid,
                "claimed_model": cfg.claimed_model,
                "provider_model": (models or {}).get(eid),
                "p_substituted": p,
                "statement": statement(p, cfg) if p is not None else "no qualified auditors yet",
                "auditors": len({r[1] for r in used}),
                "verdicts": len(used),
                "queries": sum(r[3] for r in used),
                "epochs": [min(r[0] for r in rows), max(r[0] for r in rows)],
            }
        )
    return {
        "updated_unix": int(time.time()),
        "method": "docs/02 §7: skill-weighted mean of auditors' substitution probabilities",
        "window_epochs": cfg.trust_window_epochs,
        "qualified_auditors": len(weights),
        "endpoints": out,
    }
