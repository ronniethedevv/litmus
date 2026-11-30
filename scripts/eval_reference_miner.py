"""Offline evaluation of the reference auditor (P1-T07) on real-model sample banks.

Reads models/tmp/banks/ (scripts/build_sample_banks.py). For each layout (1 or 2 endpoint
samples per prompt) and budget B in {30, 60}, simulates audits by drawing prompt subsets from
each decoy instance's bank, runs the Hamming-MMD permutation test against the miner's
reference cache, and reports:
  - AUROC (substituted vs honest) per substitute type and for the spec's variant mix
  - honest false-positive rate at p <= 0.05, split by flash-attention setting (D9 numerics)
  - a logistic calibration fitted on half of the instances and evaluated on the other half:
    expected per-task log loss and skill vs the own-share baseline (D14) under the spec mix
Writes results/<date>_reference_miner_eval.json and the default calibration.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from litmus.config import LitmusConfig
from litmus.miner.engines.calibrate import auroc, fit_logistic
from litmus.miner.engines.loglik import loglik_test
from litmus.miner.engines.met_mmd import mmd_test, to_matrix

BANKS = Path("models/tmp/banks")
L = 32
AUDITS_PER_INSTANCE = 4
N_PERM = 200
MIXED_PS = (0.1, 0.3, 0.5)
LAYOUTS = ((1, 30), (2, 30), (1, 60), (2, 60))
STAT = "mmd"  # set from --stat


def load() -> tuple[dict[int, list[Any]], list[dict[str, Any]]]:
    lls: dict[str, list[float]] = {}
    if (BANKS / "loglik.json").exists():
        lls = json.loads((BANKS / "loglik.json").read_text())
    ref = json.loads((BANKS / "ref.json").read_text())
    ref_by_p: dict[int, list[Any]] = defaultdict(list)
    for k, r in enumerate(ref["samples"]):
        ref_by_p[r["prompt_idx"]].append((r["tokens"], lls["ref"][k] if lls else None))
    insts = []
    for f in sorted(BANKS.glob("*.json")):
        if f.name in ("ref.json", "prompts.json", "loglik.json"):
            continue
        d = json.loads(f.read_text())
        by_p: dict[int, list[Any]] = defaultdict(list)
        for k, r in enumerate(d["samples"]):
            by_p[r["prompt_idx"]].append((r["tokens"], lls[f.stem][k] if lls else None))
        d["by_p"] = by_p
        d["name"] = f.stem
        insts.append(d)
    return ref_by_p, insts


def audit(
    get: Any,
    ref_by_p: dict[int, list[Any]],
    per: int,
    budget: int,
    rng: random.Random,
    seed: int,
) -> tuple[float, float]:
    prompts = rng.sample(sorted(ref_by_p), budget // per)
    xs, px, ys, py = [], [], [], []
    for p in prompts:
        for s in get(p, per, rng):
            xs.append(s)
            px.append(p)
        for s in ref_by_p[p]:
            ys.append(s)
            py.append(p)
    if STAT == "loglik":
        r = loglik_test(
            np.array([x[1] for x in xs]),
            np.array(px),
            np.array([y[1] for y in ys]),
            np.array(py),
            n_perm=N_PERM,
            seed=seed,
        )
    else:
        r = mmd_test(
            to_matrix([x[0] for x in xs], L),
            np.array(px),
            to_matrix([y[0] for y in ys], L),
            np.array(py),
            n_perm=N_PERM,
            seed=seed,
        )
    return r.z, r.p_value


def from_bank(inst: dict[str, Any]) -> Any:
    def get(p: int, per: int, rng: random.Random) -> list[Any]:
        samples = inst["by_p"][p]
        return rng.sample(samples, per) if per < len(samples) else list(samples)

    return get


def mixed(h: dict[str, Any], q: dict[str, Any], prob: float) -> Any:
    def get(p: int, per: int, rng: random.Random) -> list[Any]:
        idx = rng.sample(range(len(h["by_p"][p])), per)
        return [(q if rng.random() < prob else h)["by_p"][p][i] for i in idx]

    return get


def ll(p: float, y: int) -> float:
    return -math.log(p if y else 1.0 - p)


def evaluate_layout(
    per: int,
    budget: int,
    ref_by_p: dict[int, list[Any]],
    insts: list[dict[str, Any]],
    mix: dict[str, float],
    seed0: int,
) -> dict[str, Any]:
    honest = [i for i in insts if i["kind"] == "honest"]
    quant = [i for i in insts if i["kind"] == "quantized"]
    b_stds = sorted({i["b_std"] for i in insts if i["kind"] == "perturbed"})
    seed = seed0
    rng = random.Random(1000 * per + budget)
    rows: list[dict[str, Any]] = []  # one per audit

    def run(kind: str, get: Any, split: int, **meta: Any) -> None:
        nonlocal seed
        for _ in range(AUDITS_PER_INSTANCE):
            seed += 1
            z, p = audit(get, ref_by_p, per, budget, rng, seed)
            rows.append({"kind": kind, "z": z, "p": p, "split": split, **meta})

    for k, inst in enumerate(insts):
        meta = {"b_std": inst.get("b_std"), "fa": inst["flash_attn"]}
        run(inst["kind"], from_bank(inst), k % 2, **meta)
    for prob in MIXED_PS:
        for k in range(8):
            h, q = honest[k % len(honest)], quant[k % len(quant)]
            run("mixed", mixed(h, q, prob), k % 2, p_mix=prob, fa=h["flash_attn"])

    def z_of(pred: Any) -> list[float]:
        return [r["z"] for r in rows if pred(r)]

    hz = z_of(lambda r: r["kind"] == "honest")

    def auc(pred: Any) -> float:
        pz = z_of(pred)
        return auroc(pz + hz, [1] * len(pz) + [0] * len(hz))

    per_type = {"quantized": auc(lambda r: r["kind"] == "quantized")}
    for b in b_stds:
        per_type[f"perturbed_b{b}"] = auc(
            lambda r, b=b: r["kind"] == "perturbed" and r["b_std"] == b
        )
    for prob in MIXED_PS:
        per_type[f"mixed_p{prob}"] = auc(
            lambda r, prob=prob: r["kind"] == "mixed" and r["p_mix"] == prob
        )
    mixed_auc = sum(per_type[f"mixed_p{q}"] for q in MIXED_PS) / len(MIXED_PS)
    choices: list[tuple[str, tuple[float, ...]]] = [(f"b{b}", (b,)) for b in b_stds]
    if len(b_stds) > 1:
        choices.append(("ladder", tuple(b_stds)))  # D15: strength drawn per task
    spec_auc = {
        key: mix["quantized"] * per_type["quantized"]
        + mix["evader"] * per_type["quantized"]  # stealthy audits see the substitute
        + mix["perturbed"] * sum(per_type[f"perturbed_b{b}"] for b in bs) / len(bs)
        + mix["mixed"] * mixed_auc
        for key, bs in choices
    }
    fpr = {
        f"fa_{fa}": float(
            np.mean([r["p"] <= 0.05 for r in rows if r["kind"] == "honest" and r["fa"] == fa])
        )
        for fa in (False, True)
    }

    # Calibration: fit on split 0, evaluate on split 1, under the spec mix (pi = 0.6).
    calib: dict[str, Any] = {}
    for key, bs in choices:

        def wtype(r: dict[str, Any], bs: tuple[float, ...] = bs) -> tuple[int, float] | None:
            if r["kind"] == "honest":
                return 0, 0.4
            if r["kind"] == "quantized":
                return 1, 0.6 * (mix["quantized"] + mix["evader"])
            if r["kind"] == "perturbed" and r["b_std"] in bs:
                return 1, 0.6 * mix["perturbed"]
            if r["kind"] == "mixed":
                return 1, 0.6 * mix["mixed"] / len(MIXED_PS)
            return None

        def group(split: int) -> list[tuple[float, int, float]]:
            g = []
            for r in rows:
                w = wtype(r)
                if w is not None and r["split"] == split:
                    g.append((r["z"], w[0], w[1]))
            return g

        def weights(g: list[tuple[float, int, float]]) -> list[float]:
            totals: dict[float, int] = defaultdict(int)
            for _, _, w in g:
                totals[w] += 1
            return [w / totals[w] for _, _, w in g]  # each type sums to its spec weight

        train, test = group(0), group(1)
        cal = fit_logistic(
            [z for z, _, _ in train], [y for _, y, _ in train], weights=weights(train)
        )
        tw = weights(test)
        exp_ll = sum(w * ll(cal(z), y) for (z, y, _), w in zip(test, tw, strict=True))
        exp_ll /= sum(tw)
        base = -(0.6 * math.log(0.6) + 0.4 * math.log(0.4))
        if STAT == "loglik" and per == 1 and budget == 30 and key == "ladder":
            both = train + test  # shipped default: production layout, fitted on every audit
            fit_logistic(
                [z for z, _, _ in both], [y for _, y, _ in both], weights=weights(both)
            ).save(Path("litmus/miner/engines/calibration_default.json"))
        calib[key] = {
            "a": cal.a,
            "b": cal.b,
            "heldout_expected_log_loss": exp_ll,
            "baseline_log_loss": base,
            "expected_skill_per_task": base - exp_ll,
        }
    res: dict[str, Any] = {
        "samples_per_prompt": per,
        "budget": budget,
        "n_audits": len(rows),
        "auroc_per_type": per_type,
        "auroc_spec_mix": spec_auc,
        "honest_false_positive_rate_p05": fpr,
        "calibration": calib,
    }
    print(
        f"per={per} B={budget}: spec AUROC {spec_auc} FPR {fpr} skill "
        f"{ {k: round(v['expected_skill_per_task'], 3) for k, v in calib.items()} }",
        flush=True,
    )
    return res


def main() -> None:
    global STAT, BANKS
    ap = argparse.ArgumentParser()
    ap.add_argument("--stat", choices=["mmd", "loglik"], default="mmd")
    ap.add_argument("--banks", default=str(BANKS))
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    STAT = args.stat
    BANKS = Path(args.banks)
    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    mix = cfg.effective_variant_mix()  # quantized, perturbed, mixed, evader
    ref_by_p, insts = load()
    out: dict[str, Any] = {"date": dt.date.today().isoformat(), "layouts": {}}
    for k, (per, budget) in enumerate(LAYOUTS):
        out["layouts"][f"per{per}_B{budget}"] = evaluate_layout(
            per, budget, ref_by_p, insts, mix, seed0=100_000 * k
        )
    out["config"] = {
        "L": L,
        "audits_per_instance": AUDITS_PER_INSTANCE,
        "n_perm": N_PERM,
        "mixed_ps": MIXED_PS,
        "variant_mix": mix,
        "pi": 0.6,
        "n_instances": {
            k: sum(i["kind"] == k for i in insts) for k in ("honest", "perturbed", "quantized")
        },
        "ref_samples_per_prompt": 4,
        "temperature": 0.7,
        "max_tokens": 32,
        "note": "evader under stealthy audits (distinct prompts, <= 2 each, paced) "
        "always serves the substitute, so it is scored as quantized; "
        "mixed decoys are synthesised from honest + quantized banks",
    }
    out["statistic"] = STAT
    suffix = ("" if STAT == "mmd" else "_loglik") + args.tag
    path = Path("results") / f"{out['date']}_reference_miner_eval{suffix}.json"
    path.write_text(json.dumps(out, indent=2))
    print("wrote", path)


if __name__ == "__main__":
    main()
