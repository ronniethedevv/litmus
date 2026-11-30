"""Private leaderboard page from the validator's SQLite store (P4-T01).

  python -m litmus.report.leaderboard --db ~/.litmus/validator.sqlite \
      [--names ~/.litmus/addresses.json] [--out leaderboard.html] [--title ...]

One self-contained HTML file (no external scripts): smoothed skill per miner over epochs,
current weight shares, and the per-epoch commit/reveal log with verdict receipts. It reads
only the store, so it works the same for the docker smoke run and the live testnet validator.
"""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
from pathlib import Path
from typing import Any

ROLE_BY_NAME = {
    "miner1": "honest",
    "miner2": "honest",
    "miner3": "honest",
    "miner4": "naive_repeat",
    "miner5": "lazy",
    "owner": "owner",
    "validator": "validator",
}


def load(db_path: Path, names_path: Path | None) -> dict[str, Any]:
    names: dict[str, str] = {}
    if names_path and names_path.exists():
        names = {v: k for k, v in json.loads(names_path.read_text()).items() if k != "coldkey"}
    db = sqlite3.connect(str(db_path))
    rows = db.execute(
        "SELECT epoch, hotkey, skill, ema, weight FROM epoch_scores ORDER BY epoch"
    ).fetchall()
    epochs = db.execute(
        "SELECT epoch, commitment, reveal, created, weights FROM epochs ORDER BY epoch"
    ).fetchall()
    scored = {r[1] for r in rows}
    hotkeys = sorted(scored, key=lambda h: (names.get(h, "~"), h))
    series = []
    for hk in hotkeys:
        name = names.get(hk, hk[:8] + "…")
        series.append(
            {
                "name": name,
                "role": ROLE_BY_NAME.get(name, ""),
                "hotkey": hk,
                "points": [
                    {"epoch": e, "ema": ema, "skill": sk, "weight": w}
                    for e, h, sk, ema, w in rows
                    if h == hk
                ],
            }
        )
    log = []
    for e, c, r, created, _ in epochs:
        cj = json.loads(c)
        rj = json.loads(r) if r else None
        log.append(
            {
                "epoch": e,
                "created": created,
                "h_seed": cj["h_seed"],
                "randomness_block": cj["randomness_block"],
                "revealed": rj is not None,
                "miners": len(rj["responsive_miners"]) if rj else None,
                "receipts": len(rj.get("verdict_hashes", {})) if rj else None,
            }
        )
    last = max((r[0] for r in rows), default=None)
    # the weights the validator actually set, including the D26 owner fallback
    set_w: dict[str, float] = next(
        (json.loads(w) for e, _, _, _, w in epochs if e == last and w), {}
    )
    ordered = sorted(set_w.items(), key=lambda kv: -float(kv[1]))
    shares = [
        {
            "name": names.get(h, "owner (no miner positive)" if h not in scored else h[:8]),
            "weight": float(w),
        }
        for h, w in ordered
    ]
    return {"series": series, "log": log, "last_epoch": last, "shares": shares}


PAGE = (Path(__file__).with_name("leaderboard.html")).read_text()


def render(data: dict[str, Any], title: str) -> str:
    blob = json.dumps(data).replace("</", "<\\/")
    return (
        PAGE.replace("__DATA__", blob)
        .replace("__TITLE__", html.escape(title))
        .replace("__LAST__", str(data["last_epoch"]))
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--names", default=str(Path.home() / ".litmus" / "addresses.json"))
    ap.add_argument("--out", default="leaderboard.html")
    ap.add_argument("--title", default="Litmus leaderboard")
    a = ap.parse_args()
    data = load(Path(a.db).expanduser(), Path(a.names).expanduser())
    Path(a.out).write_text(render(data, a.title))
    print(f"wrote {a.out}: {len(data['series'])} miners, {len(data['log'])} epochs")


if __name__ == "__main__":
    main()
