"""Offline multi-epoch simulation (docs/02 §5-§6; roadmap P1-T09).

Each epoch: build the schedule with the production assignment code (D11/D12), serve every
audited miner's tasks from the simulated world, collect verdicts (copier last, so it can copy
peers), score with the production scoring code (D2/D3/D14), update EMAs for audited miners
only, and compute weights. Writes per-epoch and per-task CSVs plus a summary JSON with the
configuration, so every number is reproducible from (seed, config, world).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from litmus.config import LitmusConfig
from litmus.decoys.evader import AuditDetector
from litmus.miner.adversarial import Copier, EpochContext, Probe, Strategy
from litmus.protocol import Variant
from litmus.scoring import probs_with_missing, raw_skill, update_scores, weights
from litmus.sim.env import SimEndpoint, World
from litmus.validator.assign import build_schedule


@dataclass
class SimResult:
    epoch_rows: list[dict[str, Any]] = field(default_factory=list)
    task_rows: list[dict[str, Any]] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)


def simulate(
    world: World, roster: dict[str, Strategy], cfg: LitmusConfig, epochs: int, seed: int
) -> SimResult:
    res = SimResult()
    sim_seed = seed.to_bytes(32, "big")
    scores: dict[str, float] = {}
    for epoch in range(epochs):
        block_hash = f"0xsim{seed:x}{epoch:06d}"  # stands in for the randomness block hash
        responsive = sorted(
            m
            for m in roster
            if getattr(roster[m], "online", lambda e, sc: True)(epoch, scores.get(m, 0.0))
        )
        sched = build_schedule(
            epoch=epoch,
            seed=sim_seed,
            randomness_block=epoch,
            block_hash=block_hash,
            responsive_miners=responsive,
            cfg=cfg,
        )
        erng = random.Random(f"{seed}|{epoch}")
        endpoints: dict[str, dict[str, SimEndpoint]] = {}
        for miner in sched.audited_miners:
            endpoints[miner] = {}
            for e in sched.entries_for(miner):
                det = None
                if e.variant is Variant.EVADER:
                    det = AuditDetector(
                        cfg.evader_repeat_r,
                        cfg.evader_window_s,
                        cfg.evader_burst_threshold(),
                        cfg.evader_burst_window_s,
                    )
                endpoints[miner][e.token] = world.endpoint(e, cfg.budget_b, det, erng)
        verdicts: dict[str, dict[str, float]] = {}
        order = sorted(sched.audited_miners, key=lambda m: isinstance(roster[m], Copier))
        for miner in order:
            peers = {h: [verdicts[h][t] for t in sorted(verdicts[h])] for h in verdicts}
            ctx = EpochContext(
                rng=random.Random(f"{seed}|{epoch}|{miner}"),
                budget=cfg.budget_b,
                n_prompts=len(world.prompts),
                deadline_s=float(cfg.audit_deadline_s),
                ref_scores=world.ref_scores,
                peers=peers,
                repeat_prompts=getattr(world, "repeat_prompts", ()),
            )
            tasks: dict[str, Probe] = dict(endpoints[miner])
            verdicts[miner] = roster[miner].audit(tasks, ctx)
        skills: dict[str, float] = {}
        for miner in sched.audited_miners:
            entries = [e for e in sched.entries_for(miner) if not e.real_endpoint]  # unscored
            toks = [e.token for e in entries]
            labels = [int(e.label or 0) for e in entries]
            probs = probs_with_missing(toks, verdicts[miner], cfg.missing_p)
            skills[miner] = raw_skill(labels, probs, cfg.clip_lo, cfg.clip_hi)
            for e, p in zip(entries, probs, strict=True):
                ep = endpoints[miner][e.token]
                res.task_rows.append(
                    {
                        "epoch": epoch,
                        "miner": miner,
                        "strategy": roster[miner].name,
                        "variant": e.variant.value if e.variant else "real",
                        "mixed_p": e.mixed_p if e.mixed_p is not None else "",
                        "latency_masked": int(e.latency_masked),
                        "label": int(e.label or 0),
                        "p": p,
                        "queries": ep.used,
                        "served_honest_frac": (
                            sum(ep.served_honest) / len(ep.served_honest)
                            if ep.served_honest
                            else ""
                        ),
                    }
                )
        offline = [m for m in roster if m not in responsive]
        scores = update_scores(scores, skills, cfg.ema_alpha, nonresponsive=offline)
        for m in roster:
            scores.setdefault(m, 0.0)
        w = weights(scores, responsive=responsive)
        for m in sorted(roster):
            audited = m in skills
            labels_m = [int(e.label or 0) for e in sched.entries_for(m)] if audited else []
            res.epoch_rows.append(
                {
                    "epoch": epoch,
                    "miner": m,
                    "strategy": roster[m].name,
                    "audited": int(audited),
                    "online": int(m in responsive),
                    "pi_i": sum(labels_m) / len(labels_m) if labels_m else "",
                    "skill": skills.get(m, ""),
                    "ema": scores[m],
                    "weight": w.get(m, 0.0),
                }
            )
    res.scores = scores
    return res


def summarise(res: SimResult, last: int = 20) -> dict[str, Any]:
    by_m: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in res.epoch_rows:
        by_m[r["miner"]].append(r)
    epochs = max(r["epoch"] for r in res.epoch_rows) + 1
    out: dict[str, Any] = {"miners": {}}
    for m, rows in sorted(by_m.items()):
        sk = [r["skill"] for r in rows if r["audited"]]
        tail = [r["weight"] for r in rows if r["epoch"] >= epochs - last]
        out["miners"][m] = {
            "strategy": rows[0]["strategy"],
            "epochs_audited": len(sk),
            "mean_raw_skill": statistics.mean(sk) if sk else None,
            "se_raw_skill": statistics.stdev(sk) / len(sk) ** 0.5 if len(sk) > 1 else None,
            "final_ema": rows[-1]["ema"],
            "final_weight": rows[-1]["weight"],
            f"mean_weight_last_{last}": statistics.mean(tail),
        }
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for t in res.task_rows:
        q = min(max(float(t["p"]), 0.02), 0.98)
        ll = -math.log(q if t["label"] else 1 - q)
        key = "masked" if t["latency_masked"] else t["variant"]
        groups[(t["strategy"], key)].append(ll)
        if t["label"]:
            groups[(t["strategy"], "all_substituted")].append(ll)
    out["mean_log_loss_by_strategy_and_group"] = {
        f"{s}|{g}": {"mean": statistics.mean(v), "n": len(v)}
        for (s, g), v in sorted(groups.items())
    }
    ev = [t for t in res.task_rows if t["variant"] == "evader" and t["served_honest_frac"] != ""]
    out["evader_served_honest_fraction_by_strategy"] = {
        s: statistics.mean(float(t["served_honest_frac"]) for t in ev if t["strategy"] == s)
        for s in sorted({t["strategy"] for t in ev})
    }
    return out


def write(
    res: SimResult, summary: dict[str, Any], meta: dict[str, Any], out_dir: Path, tag: str
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{dt.date.today().isoformat()}_sim_{tag}"
    paths = []
    for name, rows in (("epochs", res.epoch_rows), ("tasks", res.task_rows)):
        p = out_dir / f"{stem}_{name}.csv"
        with p.open("w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=list(rows[0]))
            wr.writeheader()
            wr.writerows(rows)
        paths.append(p)
    p = out_dir / f"{stem}_summary.json"
    p.write_text(json.dumps({**meta, **summary}, indent=2, default=str))
    paths.append(p)
    return paths
