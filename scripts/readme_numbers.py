"""Keep the README's headline numbers tied to results/ (CLAUDE.md rule 3: never invent numbers).

Blocks in README.md between ``<!-- litmus:begin NAME -->`` and ``<!-- litmus:end NAME -->``
are generated from committed result files. ``--check`` (also run by the test suite) fails if
any block differs from what the results say; ``--write`` regenerates them.

  python scripts/readme_numbers.py --check
  python scripts/readme_numbers.py --write
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGG = ROOT / "results" / "2026-11-30_sim_aggregate.json"
PRED = ROOT / "results" / "2026-11-30_testnet_prediction.json"

LABELS = [
    ("honest_loglik", "Honest auditor (shipped likelihood test)"),
    ("paced_repeat", "Paced repeated prompts"),
    ("hybrid_timing", "Likelihood + timing hybrid"),
    ("naive_repeat", "Naive repeated prompts (trips the evader)"),
    ("lazy", "Lazy"),
    ("random", "Random"),
    ("copier", "Copier"),
    ("timing_only", "Timing only"),
]


def _ci(c: dict[str, float]) -> str:
    return f"{c['mean']:+.3f} [{c['lo']:+.3f}, {c['hi']:+.3f}]"


def _pct(x: float) -> str:
    return f"{100 * max(x, 0.0):.1f}%"


def sim_table() -> str:
    m = json.loads(AGG.read_text())["main"]
    rows = [
        "| Miner strategy | Skill per epoch (nats/task) | Weight per hotkey |",
        "|---|---|---|",
    ]
    for key, label in LABELS:
        rows.append(
            f"| {label} | {_ci(m['raw_skill_per_epoch'][key])} "
            f"| {_pct(m['weight_share_last20_per_hotkey'][key]['mean'])} |"
        )
    return "\n".join(rows)


def sim_robustness() -> str:
    a = json.loads(AGG.read_text())
    s, c = a["sybil"], a["collusion"]
    w = s["operator_minus_solo_weight_per_hotkey"]
    return "\n".join(
        [
            f"- **Sybils:** one operator running 3 hotkeys earns the same per hotkey as a solo"
            f" miner (difference {100 * w['mean']:+.1f} points"
            f" [{100 * w['lo']:+.1f}, {100 * w['hi']:+.1f}], {s['seeds']} seeds).",
            f"- **Collusion:** two hotkeys pooling samples gain nothing"
            f" ({_ci(c['colluder_minus_solo'])} skill, {c['seeds']} seeds).",
            f"- Brackets are 95% confidence intervals over {a['main']['seeds']} independent"
            " 50-epoch seeds.",
        ]
    )


def prediction() -> str:
    p = json.loads(PRED.read_text())
    w = p["weight_share_last20_per_hotkey_by_role"]
    r = p["ranking_every_honest_above_both_gamers"]
    return (
        f"Predicted weight per hotkey over the last 20 epochs: honest {_pct(w['honest']['mean'])},"
        f" naive repeater {_pct(w['naive_repeat']['mean'])}, lazy {_pct(w['lazy']['mean'])};"
        f" every honest miner above both gamers in {r['seeds']} of {r['of']} seeds."
    )


BLOCKS: dict[str, Callable[[], str]] = {
    "sim-table": sim_table,
    "sim-robustness": sim_robustness,
    "prediction": prediction,
}
PATTERN = re.compile(r"(<!-- litmus:begin (\S+) -->\n)(.*?)(\n<!-- litmus:end \2 -->)", re.S)


def render(text: str) -> tuple[str, list[str]]:
    seen: list[str] = []

    def sub(m: re.Match[str]) -> str:
        seen.append(m.group(2))
        return m.group(1) + BLOCKS[m.group(2)]() + m.group(4)

    return PATTERN.sub(sub, text), seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--readme", default=str(ROOT / "README.md"))
    a = ap.parse_args()
    path = Path(a.readme)
    text = path.read_text()
    new, seen = render(text)
    if a.write:
        path.write_text(new)
        print("updated blocks:", ", ".join(seen))
        return 0
    missing = sorted(set(BLOCKS) - set(seen))
    if new != text or missing:
        print("README numbers are out of date or missing blocks:", missing or "(content differs)")
        return 1
    print("README numbers match results/:", ", ".join(seen))
    return 0


if __name__ == "__main__":
    sys.exit(main())
