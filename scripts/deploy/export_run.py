"""Export the live testnet run into results/ (P3-T04). Read-only.

  python scripts/deploy/export_run.py [--date YYYY-MM-DD] [--out results]

Reads ~/.litmus/validator.sqlite (per-epoch skill, EMA, weights, commitments, reveals),
~/.litmus/metagraph.jsonl (on-chain incentive history from snapshot.py) and
~/.litmus/addresses.json (hotkey names), and writes:
  <date>_testnet_epochs.csv       epoch, name, hotkey, role, skill, ema, weight
  <date>_testnet_incentive.csv    time, block, name, hotkey, incentive, emission (our neurons)
  <date>_testnet_audit_trail.jsonl one line per epoch: commitment, reveal, weights
  <date>_testnet_summary.json     per neuron: epochs audited, mean skill, final EMA, mean
                                  weight and mean incentive over the last 24 h of snapshots
LIVE TESTNET numbers, not simulated.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sqlite3
import statistics
from pathlib import Path
from typing import Any

ROLES = {
    "owner": "owner",
    "validator": "validator",
    "miner1": "honest",
    "miner2": "honest",
    "miner3": "honest",
    "miner4": "naive_repeat",
    "miner5": "lazy",
}


def export(home: Path, out: Path, date: str) -> dict[str, Any]:
    names = {v: k for k, v in json.loads((home / "addresses.json").read_text()).items()}
    names.pop(next((k for k, v in names.items() if v == "coldkey"), ""), None)
    db = sqlite3.connect(str(home / "validator.sqlite"))
    rows = db.execute(
        "SELECT epoch, hotkey, skill, ema, weight FROM epoch_scores ORDER BY epoch, hotkey"
    ).fetchall()
    epochs = db.execute(
        "SELECT epoch, commitment, reveal, weights, created FROM epochs ORDER BY epoch"
    ).fetchall()
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"{date}_testnet"
    with open(f"{stem}_epochs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["epoch", "name", "hotkey", "role", "skill", "ema", "weight"])
        for e, hk, sk, ema, wt in rows:
            n = names.get(hk, "-")
            w.writerow([e, n, hk, ROLES.get(n, "other"), "" if sk is None else sk, ema, wt])
    with open(f"{stem}_audit_trail.jsonl", "w") as f:
        for e, c, r, wts, created in epochs:
            f.write(
                json.dumps(
                    {
                        "epoch": e,
                        "created_unix": created,
                        "commitment": json.loads(c),
                        "reveal": json.loads(r) if r else None,
                        "weights": json.loads(wts) if wts else None,
                    }
                )
                + "\n"
            )
    snaps = []
    mpath = home / "metagraph.jsonl"
    if mpath.exists():
        snaps = [json.loads(x) for x in mpath.read_text().splitlines() if x.strip()]
    with open(f"{stem}_incentive.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_utc", "block", "name", "hotkey", "uid", "incentive", "emission_alpha"])
        for s in snaps:
            for n in s["neurons"]:
                if n["hotkey"] in names:
                    w.writerow(
                        [
                            s["time_utc"],
                            s["block"],
                            names[n["hotkey"]],
                            n["hotkey"],
                            n["uid"],
                            n["incentive"],
                            n["emission_alpha"],
                        ]
                    )
    last_t = dt.datetime.fromisoformat(snaps[-1]["time_utc"]) if snaps else None
    recent = [
        s
        for s in snaps
        if last_t and dt.datetime.fromisoformat(s["time_utc"]) >= last_t - dt.timedelta(hours=24)
    ]
    per: dict[str, Any] = {}
    for hk, name in sorted(names.items(), key=lambda kv: kv[1]):
        mine = [r for r in rows if r[1] == hk]
        sk = [r[2] for r in mine if r[2] is not None]
        inc = [n["incentive"] for s in recent for n in s["neurons"] if n["hotkey"] == hk]
        per[name] = {
            "role": ROLES.get(name, "other"),
            "hotkey": hk,
            "epochs_audited": len(sk),
            "mean_skill": statistics.mean(sk) if sk else None,
            "final_ema": mine[-1][3] if mine else None,
            "mean_weight": statistics.mean(r[4] for r in mine) if mine else None,
            "mean_incentive_last_24h": statistics.mean(inc) if inc else None,
        }
    summary = {
        "LIVE_TESTNET": True,
        "netuid": snaps[-1]["netuid"] if snaps else None,
        "epochs": len(epochs),
        "epochs_revealed": sum(1 for e in epochs if e[2]),
        "first_epoch_utc": dt.datetime.fromtimestamp(epochs[0][4], dt.UTC).isoformat()
        if epochs
        else None,
        "last_epoch_utc": dt.datetime.fromtimestamp(epochs[-1][4], dt.UTC).isoformat()
        if epochs
        else None,
        "snapshots": len(snaps),
        "neurons": per,
    }
    Path(f"{stem}_summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--out", default="results")
    ap.add_argument("--home", default=str(Path.home() / ".litmus"))
    a = ap.parse_args()
    s = export(Path(a.home), Path(a.out), a.date)
    print(json.dumps({k: v for k, v in s.items() if k != "neurons"}, indent=2))
    for name, v in s["neurons"].items():
        print(
            f"{name:10s} {v['role']:13s} audited {v['epochs_audited']:3d}  "
            f"skill {v['mean_skill']}  ema {v['final_ema']}  "
            f"incentive {v['mean_incentive_last_24h']}"
        )


if __name__ == "__main__":
    main()
