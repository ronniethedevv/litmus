"""Full-size bank set for the approved D15 ladder (P1-T07 re-run).

Reuses: ref cache, 10 honest instances (models/tmp/banks), pilot instances that match the
approved recipe (LoRA 0.02 / 0.05 x2 each, Q3_K_M-mix x2). Adds: LoRA 0.02 x4, LoRA 0.05 x4
(flash-attention alternating), and 3 fresh quant mixes from the production recipe
(``derive_quant_mix`` over Q4_0 / Q3_K_M bases) x2 instances each. Same prompts and sampling
as build_sample_banks.py. Writes models/tmp/banks_full/ (and its loglik.json for reused
banks); score the new banks with score_banks_loglik.py afterwards.
"""

from __future__ import annotations

import json
import secrets
import shutil
from pathlib import Path
from typing import Any

from litmus.config import LitmusConfig
from litmus.decoys.engine import LlamaEngine, Route
from litmus.decoys.substitutes import LoraSpec, build_quant_mix, derive_quant_mix

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
FP16 = "models/qwen2.5-0.5b-instruct-fp16.gguf"
MAIN, PILOT, OUT = (
    Path("models/tmp/banks"),
    Path("models/tmp/banks_pilot"),
    Path("models/tmp/banks_full"),
)
RANK = 8


def main() -> None:
    cfg = LitmusConfig(_env_file=None)
    OUT.mkdir(parents=True, exist_ok=True)
    ll: dict[str, list[float]] = {}
    main_ll = json.loads((MAIN / "loglik.json").read_text())
    pilot_ll = json.loads((PILOT / "loglik.json").read_text())
    for f in ["prompts.json", "ref.json", *[p.name for p in MAIN.glob("honest_*.json")]]:
        shutil.copy(MAIN / f, OUT / f)
        if f != "prompts.json":
            ll[f[:-5]] = main_ll[f[:-5]]
    for stem in [
        "perturbed_0.02_0",
        "perturbed_0.02_1",
        "perturbed_0.05_0",
        "perturbed_0.05_1",
        "quantized_q3km_mix_0",
        "quantized_q3km_mix_1",
    ]:
        shutil.copy(PILOT / f"{stem}.json", OUT / f"{stem}.json")
        ll[stem] = pilot_ll[stem]
    (OUT / "loglik.json").write_text(json.dumps(ll))
    pool = json.loads((OUT / "prompts.json").read_text())

    def bank(eng: LlamaEngine, route: Route) -> list[dict[str, Any]]:
        rows = []
        for i, p in enumerate(pool):
            for _ in range(2):
                c = eng.complete(
                    route,
                    messages=[{"role": "user", "content": p}],
                    prompt=None,
                    max_tokens=cfg.max_tokens,
                    temperature=cfg.t_min,
                    top_p=1.0,
                    seed=secrets.randbits(31),
                )
                ids = (
                    eng._llms[route.base].tokenize(c.text.encode(), add_bos=False, special=False)
                    if c.text
                    else []
                )
                rows.append({"prompt_idx": i, "tokens": [int(t) for t in ids][:32], "text": c.text})
        print("bank done", flush=True)
        return rows

    def save(name: str, meta: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        (OUT / f"{name}.json").write_text(json.dumps({**meta, "samples": rows}))

    for fa in (False, True):
        eng = LlamaEngine(
            {"honest": Q8}, work_dir="models/tmp/bank_loras", n_ctx=512, flash_attn=fa
        )
        for b in cfg.perturbed_b_stds:
            for i in range(2):
                seed = secrets.randbits(31)
                save(
                    f"perturbed_{b}_full_fa{int(fa)}_{i}",
                    {"kind": "perturbed", "b_std": b, "flash_attn": fa, "lora_seed": seed},
                    bank(eng, Route("honest", LoraSpec(seed, RANK, b))),
                )
        del eng
    for m in range(3):
        mix_seed = secrets.randbits(31)
        base, rules = derive_quant_mix(mix_seed, cfg.quant_mix_bases)
        path = f"models/tmp/full_mix_{m}.gguf"
        build_quant_mix(FP16, path, rules, base=base)
        fa = m % 2 == 1
        eng = LlamaEngine(
            {"honest": Q8, "quantmix": path},
            work_dir="models/tmp/bank_loras",
            n_ctx=512,
            flash_attn=fa,
        )
        for i in range(2):
            seed = secrets.randbits(31)
            save(
                f"quantized_full_{m}_{i}",
                {
                    "kind": "quantized",
                    "b_std": cfg.quantized_lora_b_std,
                    "base": base,
                    "flash_attn": fa,
                    "lora_seed": seed,
                },
                bank(eng, Route("quantmix", LoraSpec(seed, RANK, cfg.quantized_lora_b_std))),
            )
        del eng
    print("done", flush=True)


if __name__ == "__main__":
    main()
