"""Pre-registered prediction for the live testnet run (P3-T05).

Aggregates the `--scenario testnet` simulation seeds (the exact live line-up: miner1-3 honest,
miner4 naive_repeat, miner5 lazy; 60 epochs = 72 h at tempo 360) into
results/<date>_testnet_prediction.json. Committed before the live run starts, so the comparison
in P3-T05 is against a forecast that could not be tuned to the outcome.

  python scripts/predict_testnet.py [--date 2026-11-30]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from aggregate_sims import ci  # scripts/ is on sys.path when run as a script

ROLE = {
    "miner1": "honest",
    "miner2": "honest",
    "miner3": "honest",
    "miner4": "naive_repeat",
    "miner5": "lazy",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--dir", default="results")
    a = ap.parse_args()
    summaries = sorted(glob.glob(f"{a.dir}/{a.date}_sim_bank_testnet_s*_summary.json"))
    if not summaries:
        raise SystemExit("no testnet-scenario runs found")
    skill: dict[str, list[float]] = defaultdict(list)
    weight: dict[str, list[float]] = defaultdict(list)
    order_ok, naive_gt_lazy, fallback, first_paid = [], [], [], []
    for path in summaries:
        s = json.loads(Path(path).read_text())
        m = s["miners"]
        by: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for name, v in m.items():
            by[ROLE[name]].append(v)
        for role, vs in by.items():
            skill[role].append(statistics.mean(v["mean_raw_skill"] for v in vs))
            weight[role].append(statistics.mean(v["mean_weight_last_20"] for v in vs))
        w = {k: v["mean_weight_last_20"] for k, v in m.items()}
        order_ok.append(
            all(w[h] > max(w["miner4"], w["miner5"]) for h in ("miner1", "miner2", "miner3"))
        )
        naive_gt_lazy.append(w["miner4"] >= w["miner5"])
        per_epoch: dict[int, float] = defaultdict(float)
        with open(path.replace("_summary.json", "_epochs.csv")) as f:
            for r in csv.DictReader(f):
                per_epoch[int(r["epoch"])] += float(r["weight"])
        unpaid = [e for e, tot in sorted(per_epoch.items()) if tot == 0.0]
        fallback.append(len(unpaid))  # D26: all weight to the owner in these epochs
        first_paid.append(next(e for e, tot in sorted(per_epoch.items()) if tot > 0.0))
    n = len(summaries)
    out = {
        "date": a.date,
        "SIMULATED_PREDICTION": True,
        "line_up": ROLE,
        "seeds": n,
        "epochs_per_seed": 60,
        "how_to_compare": (
            "Live: scripts/deploy/export_run.py. Compare per-role mean raw skill and mean weight "
            "share over the last 20 epochs with the CIs below, and the ranking. One validator, "
            "so on-chain incentive should follow the validator's weights, one tempo later "
            "(commit-reveal period 1)."
        ),
        "raw_skill_per_epoch_by_role": {k: ci(v) for k, v in sorted(skill.items())},
        "weight_share_last20_per_hotkey_by_role": {k: ci(v) for k, v in sorted(weight.items())},
        "ranking_every_honest_above_both_gamers": {"seeds": sum(order_ok), "of": n},
        "naive_repeat_weight_at_least_lazy": {"seeds": sum(naive_gt_lazy), "of": n},
        "owner_fallback_epochs_D26": ci([float(x) for x in fallback]),
        "first_epoch_with_miner_weight": ci([float(x) for x in first_paid]),
        "known_differences_from_live": [
            "Sim endpoints answer from scored real-model sample banks; live decoys generate "
            "fresh text (same model, same substitute recipes).",
            "Sim miners draw reference scores from the bank world; live miners use their own "
            "reference cache (120 prompts x 32 samples).",
            "Live timing, network failures and restarts are not simulated.",
        ],
    }
    path = Path(a.dir) / f"{a.date}_testnet_prediction.json"
    path.write_text(json.dumps(out, indent=2))
    print("wrote", path)
    print(json.dumps({k: out[k] for k in list(out)[6:12]}, indent=2))


if __name__ == "__main__":
    main()
