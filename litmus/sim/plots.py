"""Static figures for simulation results (PNG, for results/ and the docs).

Palette: the validated default categorical order (dataviz reference palette); four slots are
below 3:1 contrast on white, so every line carries a direct end label and the underlying
numbers ship as CSV next to each figure.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"


def _style(ax: Any) -> None:
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9)


def ema_lines(epoch_rows: list[dict[str, Any]], path: Path, title: str) -> None:
    import matplotlib
    import matplotlib.ticker

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    series: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in epoch_rows:
        name = "honest (mean of 3)" if r["strategy"].startswith("honest") else r["strategy"]
        series[name][int(r["epoch"])].append(float(r["ema"]))
    order = ["honest (mean of 3)", *sorted(k for k in series if not k.startswith("honest"))]
    fig, ax = plt.subplots(figsize=(8, 5), dpi=200)
    ends: list[tuple[float, str, str]] = []
    for i, name in enumerate(order):
        xs = sorted(series[name])
        ys = [statistics.mean(series[name][x]) for x in xs]
        ax.plot(xs, ys, color=SERIES[i], linewidth=2, label=name, solid_capstyle="round")
        ends.append((ys[-1], name, SERIES[i]))
    ax.axhline(0, color=TEXT2, linewidth=0.8)
    # direct end labels, nudged apart vertically so they don't collide
    ends.sort()
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * 0.045
    placed: list[float] = []
    for y, name, color in ends:
        yy = max(y, placed[-1] + gap) if placed else y
        placed.append(yy)
        ax.annotate(
            name,
            xy=(xs[-1], y),
            xytext=(xs[-1] + 1.0, yy),
            color=TEXT,
            fontsize=8,
            va="center",
            annotation_clip=False,
            arrowprops={"arrowstyle": "-", "color": color, "lw": 0.8},
        )
    ax.set_xlim(0, xs[-1] + 9)
    ax.set_xlabel("epoch", color=TEXT2, fontsize=9)
    ax.set_ylabel("smoothed skill S (EMA of raw skill, nats/task)", color=TEXT2, fontsize=9)
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    ax.legend(
        frameon=False,
        fontsize=8,
        loc="upper center",
        bbox_to_anchor=(0.45, -0.14),
        ncol=6,
        labelcolor=TEXT,
        handlelength=1.5,
        columnspacing=1.2,
    )
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def weight_bars(summary: dict[str, Any], path: Path, title: str, last: int = 20) -> None:
    import matplotlib
    import matplotlib.ticker

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    key = f"mean_weight_last_{last}"
    rows = sorted(summary["miners"].items(), key=lambda kv: kv[1][key])
    names = [m for m, _ in rows]
    vals = [v[key] for _, v in rows]
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(names) + 1.2), dpi=200)
    ax.barh(names, vals, color=SERIES[0], height=0.6)
    for i, v in enumerate(vals):
        ax.text(v + 0.005, i, f"{100 * v:.1f}%", va="center", color=TEXT, fontsize=8)
    ax.set_xlim(0, max([*vals, 0.01]) * 1.18)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(xmax=1.0, decimals=0))
    ax.set_xlabel(f"mean weight share over the last {last} epochs", color=TEXT2, fontsize=9)
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
