"""Aggregate simulation runs across seeds with 95% confidence intervals (Gate 1 review M3/M5).

Reads results/<date>_sim_bank_<tag>_summary.json for the main, sybil, collusion and
evader-share sweep runs and writes results/<date>_sim_aggregate.json. CIs are Student-t
intervals over seeds (each seed is one independent 50-epoch run).
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

# two-sided 95% Student-t quantiles by degrees of freedom
T95 = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    12: 2.179,
    15: 2.131,
    20: 2.086,
    29: 2.045,
}


def ci(xs: list[float]) -> dict[str, float]:
    n = len(xs)
    m = statistics.mean(xs)
    if n < 2:
        return {"mean": m, "lo": m, "hi": m, "n": n}
    t = T95.get(n - 1) or T95[min(T95, key=lambda d: abs(d - (n - 1)))]
    h = t * statistics.stdev(xs) / n**0.5
    return {"mean": m, "lo": m - h, "hi": m + h, "n": n}


def load(date: str, pattern: str) -> list[dict[str, Any]]:
    return [
        json.loads(Path(f).read_text())
        for f in sorted(glob.glob(f"results/{date}_sim_bank_{pattern}_summary.json"))
    ]


def per_strategy(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Per strategy: CI over seeds of the per-seed mean (over that strategy's hotkeys)."""
    skill: dict[str, list[float]] = defaultdict(list)
    weight: dict[str, list[float]] = defaultdict(list)
    for r in runs:
        by: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for v in r["miners"].values():
            by[v["strategy"]].append(v)
        for st, vs in by.items():
            skill[st].append(statistics.mean(v["mean_raw_skill"] for v in vs))
            weight[st].append(statistics.mean(v["mean_weight_last_20"] for v in vs))
    evader: dict[str, list[float]] = defaultdict(list)
    ll: dict[str, list[float]] = defaultdict(list)
    for r in runs:
        for st, f in r["evader_served_honest_fraction_by_strategy"].items():
            evader[st].append(f)
        for k, v in r["mean_log_loss_by_strategy_and_group"].items():
            ll[k].append(v["mean"])
    return {
        "raw_skill_per_epoch": {k: ci(v) for k, v in sorted(skill.items())},
        "weight_share_last20_per_hotkey": {k: ci(v) for k, v in sorted(weight.items())},
        "evader_served_honest_fraction": {k: ci(v) for k, v in sorted(evader.items())},
        "log_loss_by_strategy_and_variant": {k: ci(v) for k, v in sorted(ll.items())},
        "seeds": len(runs),
    }


def main() -> None:
    date = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
    out: dict[str, Any] = {
        "date": date,
        "SIMULATED": True,
        "note": "95% Student-t CIs over independent 50-epoch seeds",
    }
    main_runs = load(date, "main_s*")
    out["main"] = per_strategy(main_runs)
    honest_vs: dict[str, list[float]] = defaultdict(list)
    for r in main_runs:
        h = statistics.mean(
            v["mean_raw_skill"] for v in r["miners"].values() if v["strategy"].startswith("honest")
        )
        for v in r["miners"].values():
            if not v["strategy"].startswith("honest"):
                honest_vs[v["strategy"]].append(h - v["mean_raw_skill"])
    out["main"]["honest_minus_strategy_skill"] = {k: ci(v) for k, v in sorted(honest_vs.items())}
    syb = load(date, "sybil_s*")
    op = [
        statistics.mean(r["miners"][k]["mean_raw_skill"] for k in ("op_1", "op_2", "op_3"))
        for r in syb
    ]
    solo = [r["miners"]["solo"]["mean_raw_skill"] for r in syb]
    ratio = [
        sum(r["miners"][k]["mean_weight_last_20"] for k in ("op_1", "op_2", "op_3"))
        / max(r["miners"]["solo"]["mean_weight_last_20"], 1e-9)
        for r in syb
    ]
    op_w = [
        statistics.mean(r["miners"][k]["mean_weight_last_20"] for k in ("op_1", "op_2", "op_3"))
        for r in syb
    ]
    solo_w = [r["miners"]["solo"]["mean_weight_last_20"] for r in syb]
    out["sybil"] = {
        "operator_per_hotkey_skill": ci(op),
        "solo_skill": ci(solo),
        "operator_minus_solo_skill": ci([x - y for x, y in zip(op, solo, strict=True)]),
        "operator_per_hotkey_weight": ci(op_w),
        "solo_weight": ci(solo_w),
        "operator_minus_solo_weight_per_hotkey": ci(
            [x - y for x, y in zip(op_w, solo_w, strict=True)]
        ),
        "operator_total_over_solo_weight": {"median": statistics.median(ratio), "per_seed": ratio},
        "seeds": len(syb),
    }
    col = load(date, "collusion_s*")
    cs = [
        statistics.mean(r["miners"][k]["mean_raw_skill"] for k in ("col_a", "col_b")) for r in col
    ]
    ss = [
        statistics.mean(r["miners"][k]["mean_raw_skill"] for k in ("solo_a", "solo_b")) for r in col
    ]
    out["collusion"] = {
        "colluder_per_hotkey_skill": ci(cs),
        "solo_per_hotkey_skill": ci(ss),
        "colluder_minus_solo": ci([a - b for a, b in zip(cs, ss, strict=True)]),
        "seeds": len(col),
    }
    sweep: dict[str, list[dict[str, Any]]] = {}
    for e in ("0.2", "0.35", "0.5"):
        sweep[e] = load(date, f"evader{e}_s*")
    out["evader_share_sweep"] = {
        e: {
            st: ci(
                [
                    statistics.mean(
                        v["mean_raw_skill"] for v in r["miners"].values() if v["strategy"] == st
                    )
                    for r in runs
                ]
            )
            for st in ("honest_loglik", "naive_repeat", "paced_repeat")
        }
        for e, runs in sweep.items()
        if runs
    }
    path = Path(f"results/{date}_sim_aggregate.json")
    path.write_text(json.dumps(out, indent=2))
    print("wrote", path)


if __name__ == "__main__":
    main()
