"""Compare reference tests on identical simulated audits (P1-T07, D18).

Tests: RUT with the log-rank score (paper), RUT with the log-likelihood score, and the
mean-log-likelihood permutation test (D16). One endpoint sample per prompt; budgets B in
{30, 60}; reference cache m in {4, 8, 16, 32} samples per prompt. Reports AUROC per
substitute type and for the spec mix with the D15 ladder, the honest false-positive rate
at p <= 0.05, and a held-out calibration's expected skill per task (pi = 0.6).
Writes results/<date>_rut_eval.json.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from litmus.config import LitmusConfig
from litmus.miner.engines.calibrate import auroc, fit_logistic
from litmus.miner.engines.loglik import loglik_test
from litmus.miner.engines.rut import rut_test

AUDITS = 4
MIXED_PS = (0.1, 0.3, 0.5)
BUDGETS = (30, 60)
MS = (4, 8, 16, 32)
TESTS = ("rut_logrank", "rut_loglik", "perm_loglik")


def main() -> None:
    banks = Path(sys.argv[1] if len(sys.argv) > 1 else "models/tmp/banks_full")
    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    mix = cfg.effective_variant_mix()
    sc = json.loads((banks / "scores.json").read_text())
    ref: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for stem in ("ref", "ref_extra"):
        d = json.loads((banks / f"{stem}.json").read_text())
        for k, s in enumerate(d["samples"]):
            ref[s["prompt_idx"]].append((sc[stem]["ll"][k], sc[stem]["lr"][k]))
    insts = []
    for f in sorted(banks.glob("*.json")):
        if f.stem in ("ref", "ref_extra", "prompts", "loglik", "scores") or f.stem not in sc:
            continue
        d = json.loads(f.read_text())
        by_p: dict[int, list[tuple[float, float]]] = defaultdict(list)
        for k, s in enumerate(d["samples"]):
            by_p[s["prompt_idx"]].append((sc[f.stem]["ll"][k], sc[f.stem]["lr"][k]))
        insts.append(
            {"kind": d["kind"], "b_std": d.get("b_std"), "fa": d["flash_attn"], "by_p": by_p}
        )
    honest = [i for i in insts if i["kind"] == "honest"]
    quant = [i for i in insts if i["kind"] == "quantized"]
    b_stds = sorted({i["b_std"] for i in insts if i["kind"] == "perturbed"})

    def endpoints() -> list[tuple[str, Any, int, dict[str, Any]]]:
        eps = []
        for k, inst in enumerate(insts):

            def get(p: int, rng: random.Random, inst: dict[str, Any] = inst) -> tuple:
                return rng.choice(inst["by_p"][p])

            eps.append((inst["kind"], get, k % 2, {"b_std": inst["b_std"], "fa": inst["fa"]}))
        for prob in MIXED_PS:
            for k in range(8):
                h, q = honest[k % len(honest)], quant[k % len(quant)]

                def getm(p: int, rng: random.Random, h=h, q=q, prob=prob) -> tuple:
                    return rng.choice((q if rng.random() < prob else h)["by_p"][p])

                eps.append(("mixed", getm, k % 2, {"p_mix": prob, "fa": h["fa"]}))
        return eps

    out: dict[str, Any] = {"date": dt.date.today().isoformat(), "results": {}}
    seed = 0
    for budget in BUDGETS:
        for m in MS:
            rng = random.Random(budget * 100 + m)
            rows: dict[str, list[dict[str, Any]]] = {t: [] for t in TESTS}
            for kind, get, split, meta in endpoints():
                for _ in range(AUDITS):
                    seed += 1
                    prompts = rng.sample(sorted(ref), budget)
                    xs = [get(p, rng) for p in prompts]
                    refs = [rng.sample(ref[p], m) for p in prompts]
                    res = {
                        "rut_logrank": rut_test(
                            [x[1] for x in xs], [[r[1] for r in rr] for rr in refs], seed=seed
                        ),
                        "rut_loglik": rut_test(
                            [x[0] for x in xs], [[r[0] for r in rr] for rr in refs], seed=seed
                        ),
                        "perm_loglik": loglik_test(
                            np.array([x[0] for x in xs]),
                            np.arange(budget),
                            np.array([r[0] for rr in refs for r in rr]),
                            np.repeat(np.arange(budget), m),
                            n_perm=200,
                            seed=seed,
                        ),
                    }
                    for t in TESTS:
                        rows[t].append(
                            {
                                "kind": kind,
                                "split": split,
                                "z": res[t].z,
                                "p": res[t].p_value,
                                **meta,
                            }
                        )
            for t in TESTS:
                out["results"][f"{t}_B{budget}_m{m}"] = summarise(rows[t], b_stds, mix)
            print(
                f"B={budget} m={m}: "
                + "  ".join(
                    f"{t} AUROC {out['results'][f'{t}_B{budget}_m{m}']['auroc_spec_ladder']:.3f} "
                    f"skill {out['results'][f'{t}_B{budget}_m{m}']['expected_skill_per_task']:.3f}"
                    for t in TESTS
                ),
                flush=True,
            )
    out["config"] = {
        "audits_per_endpoint": AUDITS,
        "budgets": BUDGETS,
        "ref_per_prompt": MS,
        "samples_per_prompt": 1,
        "variant_mix": mix,
        "pi": 0.6,
        "perturbed_b_stds": b_stds,
        "temperature": cfg.t_min,
        "max_tokens": cfg.max_tokens,
        "n_instances": {
            k: sum(i["kind"] == k for i in insts) for k in ("honest", "perturbed", "quantized")
        },
        "note": "evader under stealthy audits is scored as quantized; mixed decoys "
        "synthesised from honest + quantized banks",
    }
    path = Path("results") / f"{out['date']}_rut_eval.json"
    path.write_text(json.dumps(out, indent=2))
    print("wrote", path, flush=True)


def summarise(
    rows: list[dict[str, Any]], b_stds: list[float], mix: dict[str, float]
) -> dict[str, Any]:
    hz = [r["z"] for r in rows if r["kind"] == "honest"]

    def auc(pred: Any) -> float:
        pz = [r["z"] for r in rows if pred(r)]
        return auroc(pz + hz, [1] * len(pz) + [0] * len(hz))

    per = {"quantized": auc(lambda r: r["kind"] == "quantized")}
    for b in b_stds:
        per[f"perturbed_b{b}"] = auc(lambda r, b=b: r["kind"] == "perturbed" and r["b_std"] == b)
    for q in MIXED_PS:
        per[f"mixed_p{q}"] = auc(lambda r, q=q: r["kind"] == "mixed" and r["p_mix"] == q)
    lad = (
        (mix["quantized"] + mix["evader"]) * per["quantized"]
        + mix["perturbed"] * sum(per[f"perturbed_b{b}"] for b in b_stds) / len(b_stds)
        + mix["mixed"] * sum(per[f"mixed_p{q}"] for q in MIXED_PS) / len(MIXED_PS)
    )

    def w(r: dict[str, Any]) -> tuple[int, float] | None:
        if r["kind"] == "honest":
            return 0, 0.4
        if r["kind"] == "quantized":
            return 1, 0.6 * (mix["quantized"] + mix["evader"])
        if r["kind"] == "perturbed":
            return 1, 0.6 * mix["perturbed"]
        return 1, 0.6 * mix["mixed"]

    def group(split: int | None) -> tuple[list[float], list[int], list[float]]:
        g = [(r["z"], *w(r)) for r in rows if split is None or r["split"] == split]  # type: ignore[misc]
        cnt: dict[float, int] = defaultdict(int)
        for _, _, wt in g:
            cnt[wt] += 1
        return [z for z, _, _ in g], [y for _, y, _ in g], [wt / cnt[wt] for _, _, wt in g]

    z0, y0, w0 = group(0)
    z1, y1, w1 = group(1)
    cal = fit_logistic(z0, y0, weights=w0)
    exp_ll = sum(
        wt * -math.log(cal(z) if y else 1 - cal(z)) for z, y, wt in zip(z1, y1, w1, strict=True)
    ) / sum(w1)
    base = -(0.6 * math.log(0.6) + 0.4 * math.log(0.4))
    za, ya, wa = group(None)
    full = fit_logistic(za, ya, weights=wa)
    return {
        "auroc_per_type": per,
        "auroc_spec_ladder": lad,
        "honest_fpr_p05": float(np.mean([r["p"] <= 0.05 for r in rows if r["kind"] == "honest"])),
        "expected_skill_per_task": base - exp_ll,
        "heldout_log_loss": exp_ll,
        "baseline_log_loss": base,
        "calibration_all_audits": {"a": full.a, "b": full.b},
    }


if __name__ == "__main__":
    main()
