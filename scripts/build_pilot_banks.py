"""Pilot: stronger secret substitutes (P1-T07 follow-up). Same prompts, sampling and
layout as build_sample_banks.py; reuses its reference cache. Writes models/tmp/banks_pilot/."""

from __future__ import annotations

import ctypes
import json
import secrets
import shutil
from pathlib import Path
from typing import Any

from litmus.decoys.engine import LlamaEngine, Route
from litmus.decoys.substitutes import LoraSpec, derive_quant_mix_rules

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
FP16 = "models/qwen2.5-0.5b-instruct-fp16.gguf"
SRC = Path("models/tmp/banks")
OUT = Path("models/tmp/banks_pilot")
RANK = 8


def quantize(out: str, ftype_name: str, rules: tuple[tuple[str, str], ...] = ()) -> None:
    import llama_cpp as lc

    arr = (lc.llama_model_tensor_override * (len(rules) + 1))()
    keep = []
    for i, (pat, t) in enumerate(rules):
        b = pat.encode()
        keep.append(b)
        arr[i].pattern = b
        arr[i].type = getattr(lc, f"GGML_TYPE_{t}")
    arr[len(rules)].pattern = None
    params = lc.llama_model_quantize_default_params()
    params.ftype = getattr(lc, f"LLAMA_FTYPE_MOSTLY_{ftype_name}")
    params.nthread = 4
    params.tt_overrides = ctypes.cast(arr, type(params.tt_overrides))
    assert lc.llama_model_quantize(FP16.encode(), out.encode(), ctypes.byref(params)) == 0


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for f in ("prompts.json", "ref.json"):
        shutil.copy(SRC / f, OUT / f)
    pool = json.loads((OUT / "prompts.json").read_text())

    def bank(eng: LlamaEngine, route: Route) -> list[dict[str, Any]]:
        rows = []
        for i, p in enumerate(pool):
            for _ in range(2):
                c = eng.complete(
                    route,
                    messages=[{"role": "user", "content": p}],
                    prompt=None,
                    max_tokens=32,
                    temperature=0.7,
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

    eng = LlamaEngine({"honest": Q8}, work_dir="models/tmp/bank_loras", n_ctx=512)
    for b in (0.02, 0.05, 0.1):
        for i in range(2):
            seed = secrets.randbits(31)
            save(
                f"perturbed_{b}_{i}",
                {"kind": "perturbed", "b_std": b, "flash_attn": False, "lora_seed": seed},
                bank(eng, Route("honest", LoraSpec(seed, RANK, b))),
            )
    del eng
    variants = {
        "q4_0_all": ("Q4_0", ()),
        "q3km_mix": ("Q3_K_M", derive_quant_mix_rules(2024)),
    }
    for tag, (ftype, rules) in variants.items():
        path = f"models/tmp/pilot_{tag}.gguf"
        if not Path(path).exists():
            quantize(path, ftype, rules)
        eng = LlamaEngine(
            {"honest": Q8, "quantmix": path}, work_dir="models/tmp/bank_loras", n_ctx=512
        )
        for i in range(2):
            seed = secrets.randbits(31)
            save(
                f"quantized_{tag}_{i}",
                {
                    "kind": "quantized",
                    "b_std": 0.002,
                    "tag": f"_{tag}",
                    "flash_attn": False,
                    "lora_seed": seed,
                },
                bank(eng, Route("quantmix", LoraSpec(seed, RANK, 0.002))),
            )
        del eng
    print("done", flush=True)


if __name__ == "__main__":
    main()
