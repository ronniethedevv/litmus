"""Per-instance effect sizes behind results/2026-11-30_substitute_effect_sizes.json (P1-T07).
Mean per-token log-likelihood under the claimed model of each bank's samples, minus the
reference mean for the same prompt. Run after score_banks_loglik.py."""

from __future__ import annotations

import collections
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

BANKS = Path(sys.argv[1] if len(sys.argv) > 1 else "models/tmp/banks")


def main() -> None:
    ll = json.loads((BANKS / "loglik.json").read_text())
    ref = json.loads((BANKS / "ref.json").read_text())["samples"]
    by_p: dict[int, list[float]] = collections.defaultdict(list)
    for k, s in enumerate(ref):
        by_p[s["prompt_idx"]].append(ll["ref"][k])
    refm = {p: float(np.mean(v)) for p, v in by_p.items()}
    rows: dict[str, list[dict[str, float | str | int]]] = collections.defaultdict(list)
    for name, vals in ll.items():
        if name == "ref" or not (BANKS / f"{name}.json").exists():
            continue
        d = json.loads((BANKS / f"{name}.json").read_text())
        diffs = np.array(
            [v - refm[x["prompt_idx"]] for v, x in zip(vals, d["samples"], strict=True)]
        )
        rows[f"{d['kind']}_b{d.get('b_std')}{d.get('tag', '')}"].append(
            {
                "instance": name,
                "mean_diff": float(diffs.mean()),
                "se": float(diffs.std(ddof=1) / np.sqrt(len(diffs))),
                "sd": float(diffs.std(ddof=1)),
                "n": len(diffs),
            }
        )
    for k, v in sorted(rows.items()):
        print(k, [round(float(r["mean_diff"]), 3) for r in v])
    out = {
        "date": dt.date.today().isoformat(),
        "banks": str(BANKS),
        "per_kind": rows,
        "ref_within_prompt_sd": float(
            np.std([ll["ref"][k] - refm[s["prompt_idx"]] for k, s in enumerate(ref)])
        ),
    }
    print(json.dumps({"ref_within_prompt_sd": out["ref_within_prompt_sd"]}))


if __name__ == "__main__":
    main()
