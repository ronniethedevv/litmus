"""Fit the shipped calibration on one half of the decoy instances and evaluate it on the
other half (Gate 1 review M3; D19 method).

Audits use the same simulated endpoints as the simulator (BankWorld, real-model scores):
B distinct prompts, 1 sample each, the within-prompt permutation test on mean log-likelihood
vs m local reference samples. Calibration half -> weighted logistic fit (spec mix, pi = 0.6)
-> litmus/miner/engines/calibration_default.json. Simulation half -> AUROC per type, spec-mix
AUROC, honest false-positive rate and expected skill per task, with bootstrap 95% CIs.
Writes results/<date>_calibration_split.json.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from litmus.config import LitmusConfig
from litmus.miner.engines.calibrate import Calibration, auroc, fit_logistic
from litmus.miner.engines.loglik import loglik_test
from litmus.protocol import ScheduleEntry, Variant
from litmus.sim.env import BankWorld

M_REF = 32
N_AUDITS = {
    "honest": 200,
    "quantized": 80,
    "perturbed_0.02": 80,
    "perturbed_0.05": 80,
    "mixed_0.1": 40,
    "mixed_0.3": 40,
    "mixed_0.5": 40,
}


def entry_for(kind: str, i: int) -> ScheduleEntry:
    tok = f"{kind.replace('.', '_')}_{i:05d}".ljust(20, "x")
    if kind == "honest":
        return ScheduleEntry(token=tok, miner_hotkey="m", variant=Variant.HONEST)
    if kind == "quantized":
        return ScheduleEntry(token=tok, miner_hotkey="m", variant=Variant.QUANTIZED, lora_seed=i)
    if kind.startswith("perturbed"):
        b = float(kind.split("_")[1])
        seed = 2 * i + (0 if b == 0.02 else 1)  # D15 ladder: lora_seed % 2 picks the rung
        return ScheduleEntry(token=tok, miner_hotkey="m", variant=Variant.PERTURBED, lora_seed=seed)
    p = float(kind.split("_")[1])
    return ScheduleEntry(token=tok, miner_hotkey="m", variant=Variant.MIXED, mixed_p=p, lora_seed=i)


def run_audits(world: BankWorld, cfg: LitmusConfig, seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    rows = []
    for kind, n in N_AUDITS.items():
        for i in range(n):
            ep = world.endpoint(entry_for(kind, i), cfg.budget_b, None, rng)
            prompts = rng.sample(range(len(world.prompts)), cfg.budget_b)
            xs = [ep.query(p, 1)[0][0][0] for p in prompts]
            refs = {p: [s[0] for s in world.ref_scores(p, M_REF, rng)] for p in prompts}
            r = loglik_test(
                np.array(xs),
                np.array(prompts),
                np.array([v for p in prompts for v in refs[p]]),
                np.repeat(np.array(prompts), M_REF),
                n_perm=200,
                seed=rng.randrange(2**31),
            )
            rows.append({"kind": kind, "y": 0 if kind == "honest" else 1, "z": r.z, "p": r.p_value})
    return rows


def spec_weight(kind: str, mix: dict[str, float]) -> float:
    if kind == "honest":
        return 0.4
    if kind == "quantized":
        return 0.6 * (mix["quantized"] + mix["evader"])  # stealthy audits see the substitute
    if kind.startswith("perturbed"):
        return 0.6 * mix["perturbed"] / 2
    return 0.6 * mix["mixed"] / 3


def weights(rows: list[dict[str, Any]], mix: dict[str, float]) -> list[float]:
    cnt: dict[str, int] = defaultdict(int)
    for r in rows:
        cnt[r["kind"]] += 1
    return [spec_weight(r["kind"], mix) / cnt[r["kind"]] for r in rows]


def evaluate(
    rows: list[dict[str, Any]], cal: Calibration, mix: dict[str, float]
) -> dict[str, float]:
    hz = [r["z"] for r in rows if r["kind"] == "honest"]
    per = {
        k: auroc(
            [r["z"] for r in rows if r["kind"] == k] + hz,
            [1] * sum(r["kind"] == k for r in rows) + [0] * len(hz),
        )
        for k in N_AUDITS
        if k != "honest"
    }
    spec = sum(spec_weight(k, mix) / 0.6 * per[k] for k in per)
    w = weights(rows, mix)
    ll = sum(
        wi * -math.log(cal(r["z"]) if r["y"] else 1 - cal(r["z"]))
        for r, wi in zip(rows, w, strict=True)
    ) / sum(w)
    base = -(0.6 * math.log(0.6) + 0.4 * math.log(0.4))
    fpr = float(np.mean([r["p"] <= 0.05 for r in rows if r["kind"] == "honest"]))
    return {
        "spec_auroc": spec,
        "expected_skill_per_task": base - ll,
        "honest_fpr_p05": fpr,
        **{f"auroc_{k}": v for k, v in per.items()},
    }


def main() -> None:
    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    mix = cfg.effective_variant_mix()
    lat = "results/2026-11-30_latency_pad.json"
    cal_world = BankWorld.load("models/tmp/banks_full", lat, cfg.perturbed_b_stds, split="cal")
    sim_world = BankWorld.load("models/tmp/banks_full", lat, cfg.perturbed_b_stds, split="sim")
    cal_rows = run_audits(cal_world, cfg, seed=101)
    cal = fit_logistic(
        [r["z"] for r in cal_rows], [r["y"] for r in cal_rows], weights=weights(cal_rows, mix)
    )
    sim_rows = run_audits(sim_world, cfg, seed=202)
    point = evaluate(sim_rows, cal, mix)
    rng = np.random.default_rng(7)
    by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in sim_rows:
        by_kind[r["kind"]].append(r)
    boots: dict[str, list[float]] = defaultdict(list)
    for _ in range(500):  # stratified bootstrap over audits
        sample = [g[int(j)] for g in by_kind.values() for j in rng.integers(0, len(g), len(g))]
        for k, v in evaluate(sample, cal, mix).items():
            boots[k].append(v)
    ci = {k: [float(np.quantile(v, 0.025)), float(np.quantile(v, 0.975))] for k, v in boots.items()}
    out = {
        "date": dt.date.today().isoformat(),
        "method": "perm_loglik (D19)",
        "budget": cfg.budget_b,
        "ref_per_prompt": M_REF,
        "audits": N_AUDITS,
        "fit_on": "calibration half",
        "evaluated_on": "simulation half",
        "calibration": {"a": cal.a, "b": cal.b},
        "heldout": point,
        "heldout_bootstrap_95ci": ci,
        "split": "litmus.sim.env.split_of: alternate within honest / perturbed-per-b; "
        "whole quant mixes alternate within base type",
    }
    Path(f"results/{out['date']}_calibration_split.json").write_text(json.dumps(out, indent=2))
    Path("litmus/miner/engines/calibration_default.json").write_text(
        json.dumps(
            {
                "a": cal.a,
                "b": cal.b,
                "lo": 0.02,
                "hi": 0.98,
                "provenance": {
                    "source": f"results/{out['date']}_calibration_split.json",
                    "test": "mean-log-likelihood permutation test (D19)",
                    "budget": 30,
                    "ref_per_prompt": M_REF,
                    "fitted_on": "calibration half of bank "
                    "instances (M3); the simulator uses the other half",
                    "heldout_expected_skill_per_task": point["expected_skill_per_task"],
                    "heldout_spec_auroc": point["spec_auroc"],
                },
            },
            indent=2,
        )
    )
    print(json.dumps({"calibration": out["calibration"], "heldout": point, "ci": ci}, indent=1))


if __name__ == "__main__":
    main()
