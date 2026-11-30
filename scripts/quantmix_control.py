"""Control for the quant-mix result (Gate 0 review M6).

Builds FP16 -> Q8_0 locally with NO tensor overrides and compares its greedy outputs with
the published Q8_0 and with the seeded quant mix from substitute_check.py. Reports
prompt-level and token-level differences. Writes results/<date>_quantmix_control.json.
Run from the repo root: PYTHONPATH=scripts python scripts/quantmix_control.py
"""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import time
from pathlib import Path

import llama_cpp as lc
from substitute_check import PROMPTS, build_quant_mix, generate_kw, n_diff

MD = Path("models")
WD = MD / "tmp"


def token_mismatch(a: list[str], b: list[str]) -> float:
    """Mean fraction of mismatched positions over whitespace tokens (Hamming on words)."""
    fr = []
    for x, y in zip(a, b, strict=True):
        xs, ys = x.split(), y.split()
        n = max(len(xs), len(ys), 1)
        fr.append(sum(i >= len(xs) or i >= len(ys) or xs[i] != ys[i] for i in range(n)) / n)
    return sum(fr) / len(fr)


def main() -> None:
    WD.mkdir(parents=True, exist_ok=True)
    fp16 = str(MD / "qwen2.5-0.5b-instruct-fp16.gguf")
    pub = str(MD / "qwen2.5-0.5b-instruct-q8_0.gguf")
    ctrl = str(WD / "local_q8_0.gguf")
    params = lc.llama_model_quantize_default_params()
    params.ftype = lc.LLAMA_FTYPE_MOSTLY_Q8_0
    params.nthread = 4
    t0 = time.perf_counter()
    rc = lc.llama_model_quantize(fp16.encode(), ctrl.encode(), ctypes.byref(params))
    assert rc == 0, rc
    build_s = time.perf_counter() - t0
    mix = str(WD / "quantmix.gguf")
    if not Path(mix).exists():
        build_quant_mix(fp16, mix, seed=123)
    o_pub, o_ctrl, o_mix = generate_kw(pub), generate_kw(ctrl), generate_kw(mix)
    res = {
        "date": dt.date.today().isoformat(),
        "n_prompts": len(PROMPTS),
        "max_tokens": 32,
        "decoding": "greedy",
        "control_build_s": build_s,
        "published_vs_local_q8_0": {
            "prompts_differ": n_diff(o_pub, o_ctrl),
            "word_mismatch": token_mismatch(o_pub, o_ctrl),
        },
        "local_q8_0_vs_quantmix": {
            "prompts_differ": n_diff(o_ctrl, o_mix),
            "word_mismatch": token_mismatch(o_ctrl, o_mix),
        },
        "published_vs_quantmix": {
            "prompts_differ": n_diff(o_pub, o_mix),
            "word_mismatch": token_mismatch(o_pub, o_mix),
        },
    }
    out = Path("results") / f"{res['date']}_quantmix_control.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
