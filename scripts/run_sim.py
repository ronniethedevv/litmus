"""Run the multi-epoch simulation (P1-T09) and write CSV + JSON + PNG to results/.

  python scripts/run_sim.py --world bank --epochs 50 --seed 1 --tag main
  python scripts/run_sim.py --world synthetic --epochs 50 --tag synthetic   # no model files

The bank world needs scored real-model banks (scripts/build_full_banks.py, gen_extra_refs.py,
score_banks_rut.py) and the shipped calibration (litmus/miner/engines/calibration_default.json).
All results are SIMULATED and labelled as such in their file names and summary.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.miner.adversarial import (
    Colluder,
    CollusionRing,
    Copier,
    HybridTiming,
    Lazy,
    LoglikAuditor,
    NaiveRepeat,
    PacedRepeat,
    RandomMiner,
    RutAuditor,
    TimingOnly,
)
from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.prompts import prompt_pool
from litmus.sim.env import BankWorld, LatencyModel, SyntheticWorld
from litmus.sim.plots import ema_lines, weight_bars
from litmus.sim.run import simulate, summarise, write


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", choices=["bank", "synthetic"], default="bank")
    ap.add_argument("--banks", default="models/tmp/banks_full")
    ap.add_argument("--repeat-banks", default="models/tmp/banks_repeat")
    ap.add_argument("--latency", default="results/2026-11-30_latency_pad.json")  # D22
    ap.add_argument("--calibration", default="litmus/miner/engines/calibration_default.json")
    ap.add_argument("--m", type=int, default=32)
    ap.add_argument("--method", choices=["loglik", "rut"], default="loglik")  # D19
    ap.add_argument("--score", choices=["logrank", "loglik"], default="logrank")  # RUT only
    ap.add_argument("--epochs", type=int, default=50)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--tag", default="main")
    ap.add_argument("--scenario", choices=["main", "sybil", "collusion", "testnet"], default="main")
    ap.add_argument(
        "--evader-share",
        type=float,
        default=None,
        help="D5 sweep: set the evader share of substituted decoys, rescaling the rest",
    )
    ap.add_argument("--out-dir", default="results")
    a = ap.parse_args()
    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    if a.evader_share is not None:
        others = {k: v for k, v in cfg.variant_mix.items() if k != "evader"}
        scale = (1.0 - a.evader_share) / sum(others.values())
        mix = {k: v * scale for k, v in others.items()} | {"evader": a.evader_share}
        cfg = LitmusConfig(_env_file=None, other_family_enabled=False, variant_mix=mix)
    if a.world == "bank":
        world = BankWorld.load(
            a.banks, a.latency, cfg.perturbed_b_stds, repeat_banks=a.repeat_banks, split="sim"
        )  # M3: the calibration was fitted on the other half
        if not world.repeat_prompts:
            raise SystemExit("repeat banks missing: naive_repeat can't be simulated faithfully")
        cal = Calibration.load(a.calibration)
    else:
        world = SyntheticWorld(prompt_pool(seed=0, size=60), LatencyModel(1.78, 0.21, 0.92))
        cal = Calibration(a=-1.0, b=1.0)
    idx = 1 if a.score == "logrank" else 0

    def honest() -> LoglikAuditor | RutAuditor:
        if a.method == "loglik":
            return LoglikAuditor(cal, m=a.m)
        return RutAuditor(cal, m=a.m, score_idx=idx)

    gamers = {
        "lazy": Lazy(),
        "random": RandomMiner(),
        "copier": Copier(),
        "naive_repeat": NaiveRepeat(cal, m=a.m, method=a.method, score_idx=idx),
        "paced_repeat": PacedRepeat(cal, m=a.m),
        "timing_only": TimingOnly(),
        "hybrid_timing": HybridTiming(cal, m=a.m),
    }
    if a.scenario == "main":
        roster = {"honest_a": honest(), "honest_b": honest(), "honest_c": honest(), **gamers}
    elif a.scenario == "testnet":  # P3-T05: the exact live line-up (scripts/deploy/services.sh)
        roster = {
            "miner1": honest(),
            "miner2": honest(),
            "miner3": honest(),
            "miner4": gamers["naive_repeat"],
            "miner5": gamers["lazy"],
        }
    elif a.scenario == "sybil":  # §6 row 4: one operator, 3 hotkeys, same method as a solo miner
        roster = {"op_1": honest(), "op_2": honest(), "op_3": honest(), "solo": honest(), **gamers}
    else:  # §6 row 14: two colluding hotkeys share samples within each epoch
        ring = CollusionRing()
        roster = {
            "col_a": Colluder(cal, ring, m=a.m),
            "col_b": Colluder(cal, ring, m=a.m),
            "solo_a": honest(),
            "solo_b": honest(),
            "lazy": Lazy(),
        }
    res = simulate(world, roster, cfg, a.epochs, a.seed)
    summ = summarise(res)
    meta = {
        "SIMULATED": True,
        "method": a.method,
        "scenario": a.scenario,
        "evader_share": a.evader_share,
        "world": a.world,
        "seed": a.seed,
        "epochs": a.epochs,
        "score": a.score,
        "ref_per_prompt": a.m,
        "calibration": {"a": cal.a, "b": cal.b},
        "config": cfg.model_dump(mode="json"),
        "roster": {m: s.name for m, s in roster.items()},
    }
    tag = f"{a.world}_{a.tag}"
    paths = write(res, summ, meta, Path(a.out_dir), tag)
    stem = paths[0].name.replace("_epochs.csv", "")
    ema_lines(
        res.epoch_rows,
        Path(a.out_dir) / f"{stem}_ema.png",
        f"Simulated ({a.world} world): smoothed skill per miner, {a.epochs} epochs",
    )
    weight_bars(
        summ,
        Path(a.out_dir) / f"{stem}_weights.png",
        f"Simulated ({a.world} world): weight share by miner",
    )
    for m, v in summ["miners"].items():
        print(f"{m:13s} skill {v['mean_raw_skill']:+.3f}  final w {v['final_weight']:.3f}")
    print("wrote", *[p.name for p in paths])


if __name__ == "__main__":
    main()
