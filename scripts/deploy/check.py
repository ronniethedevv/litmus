"""Phone-friendly health check for the live run (`bash scripts/deploy/services.sh check`).

Read-only. Looks at the services, the validator's store and recent logs, and prints one
OK / WARN / FAIL line per check plus the last epoch's per-miner result. Exit 1 on any FAIL.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

L = Path.home() / ".litmus"
ROLE = (
    (L / "role").read_text().strip() if (L / "role").exists() else "all"
)  # see services.sh: validator, miners or all
UNITS = (["litmus-validator"] if ROLE != "miners" else []) + (
    [f"litmus-miner@{i}" for i in range(1, 6)] if ROLE != "validator" else []
)
EPOCH_S = 360 * 12  # tempo 360 blocks x 12 s
ERROR_WORDS = ("Traceback", "failed", "Error")  # never plain "audit": "audited 5" is normal


def analyze(
    db: Path,
    names: dict[str, str],
    now: float,
    active: dict[str, str],
    logs: dict[str, list[str]],
    free_gb: float,
    check_store: bool = True,
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Returns (checks, per-miner lines). Pure, so it is testable without a VPS."""
    out: list[tuple[str, str, str]] = []
    down = [u for u, s in active.items() if s != "active"]
    out.append(("services", "FAIL" if down else "OK", f"down: {down}" if down else "all active"))
    lines: list[str] = []
    if not check_store:
        pass  # miner machine: the validator's store lives on the other machine
    elif not db.exists():
        out.append(
            ("validator store", "WARN", "no epochs yet (first one starts at the next epoch)")
        )
    else:
        con = sqlite3.connect(str(db))
        rows = con.execute(
            "SELECT epoch, reveal, weights, created FROM epochs ORDER BY epoch DESC LIMIT 2"
        ).fetchall()
        if not rows:
            out.append(("validator store", "WARN", "no epochs yet"))
        else:
            epoch, _, _, created = rows[0]
            age = now - created
            # one epoch per tempo; allow a full extra epoch before alarming
            status = "OK" if age < 2.2 * EPOCH_S else "FAIL"
            out.append(("last epoch", status, f"{epoch}, committed {age / 60:.0f} min ago"))
            done = next((r for r in rows if r[1]), None)
            if done is None:
                out.append(("reveal", "WARN", "latest epoch still running"))
            else:
                r = json.loads(done[1])
                w = json.loads(done[2] or "{}")
                resp = r["responsive_miners"]
                receipts = r.get("verdict_hashes", {})
                missing = [names.get(h, h[:8]) for h in resp if h not in receipts]
                out.append(
                    (
                        "verdicts delivered",
                        "OK" if not missing else "WARN",
                        f"{len(receipts)}/{len(resp)} responsive miners"
                        + (f"; missing {missing}" if missing else ""),
                    )
                )
                q = "SELECT hotkey, skill, ema FROM epoch_scores WHERE epoch = ?"
                skills = {h: (s, ema) for h, s, ema in con.execute(q, (done[0],))}
                for h in sorted(set(resp) | set(w), key=lambda x: names.get(x, x)):
                    sk, ema = skills.get(h, (None, None))
                    lines.append(
                        f"  {names.get(h, h[:8]):10s} skill "
                        + (f"{sk:+.3f}" if sk is not None else "   n/a")
                        + "  smoothed "
                        + (f"{ema:+.3f}" if ema is not None else "   n/a")
                        + f"  weight {100 * float(w.get(h, 0.0)):5.1f}%"
                    )
    errs = {u: [x for x in ls if any(k in x for k in ERROR_WORDS)] for u, ls in logs.items()}
    bad = {u: len(v) for u, v in errs.items() if v}
    out.append(
        (
            "errors in last 2 h of logs",
            "OK" if not bad else "WARN",
            "none" if not bad else ", ".join(f"{u}: {n}" for u, n in bad.items()),
        )
    )
    out.append(("free disk", "OK" if free_gb >= 5 else "WARN", f"{free_gb:.0f} GB"))
    return out, lines


def _active() -> dict[str, str]:
    res = {}
    for u in UNITS:
        r = subprocess.run(["systemctl", "is-active", u], capture_output=True, text=True)
        res[u] = r.stdout.strip() or "unknown"
    return res


def _logs() -> dict[str, list[str]]:
    res = {}
    for u in UNITS:
        r = subprocess.run(
            ["journalctl", "-u", u, "--since", "2 hours ago", "--no-pager", "-q", "-o", "cat"],
            capture_output=True,
            text=True,
        )
        res[u] = r.stdout.splitlines()
    return res


def main() -> None:
    names: dict[str, Any] = {}
    if (L / "addresses.json").exists():
        names = {v: k for k, v in json.loads((L / "addresses.json").read_text()).items()}
    checks, lines = analyze(
        L / "validator.sqlite",
        names,
        time.time(),
        _active(),
        _logs(),
        shutil.disk_usage(Path.home()).free / 1024**3,
        check_store=ROLE != "miners",
    )
    for name, status, detail in checks:
        print(f"{status:4s} {name}: {detail}")
    if lines:
        print("last revealed epoch (weight follows the smoothed score):")
        print("\n".join(lines))
    sys.exit(1 if any(s == "FAIL" for _, s, _ in checks) else 0)


if __name__ == "__main__":
    main()
