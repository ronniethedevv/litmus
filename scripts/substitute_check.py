"""Feasibility check for secret per-epoch substitutes (P0-T05, decision D1).

Checks, on CPU, using only pip packages (llama-cpp-python wheel + gguf):
  A. custom quant mix: llama_model_quantize from FP16 with seeded tensor-type overrides
  B. random LoRA adapter: write a GGUF adapter with gguf-py, load it via Llama(lora_path=...)
  C. serving variation: are honest outputs byte-identical across n_threads / n_batch?
For each substitute it reports build time, load time, and how many of a fixed prompt set
give a different greedy completion from the honest model. Writes
results/<date>_substitute_check.json.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import time
from pathlib import Path

import numpy as np

PROMPTS = [
    "Explain why the sky is blue in two sentences.",
    "Write a short poem about a lighthouse.",
    "List three uses of a paperclip.",
    "What is the capital of Australia?",
    "Describe the smell of rain.",
    "How do you boil an egg?",
    "Give one tip for learning a new language.",
    "Name a famous painting and its painter.",
    "What does a compiler do?",
    "Suggest a name for a pet turtle.",
    "Why do cats purr?",
    "Translate 'good morning' into French.",
]
N_LAYERS = 24  # Qwen2.5-0.5B
HIDDEN = 896


def generate(
    model: str,
    *,
    lora: str | None = None,
    n_threads: int = 4,
    n_batch: int = 128,
    max_tokens: int = 32,
    temperature: float = 0.0,
    seed: int = 0,
) -> tuple[list[str], float]:
    from llama_cpp import Llama

    t0 = time.perf_counter()
    kw = {"lora_path": lora} if lora else {}
    llm = Llama(
        model_path=model,
        n_ctx=512,
        n_threads=n_threads,
        n_batch=n_batch,
        seed=seed,
        verbose=False,
        **kw,
    )
    load_s = time.perf_counter() - t0
    outs = []
    for i, p in enumerate(PROMPTS):
        r = llm.create_chat_completion(
            messages=[{"role": "user", "content": p}],
            max_tokens=max_tokens,
            temperature=temperature,
            seed=seed + i,
        )
        outs.append(r["choices"][0]["message"]["content"])
    return outs, load_s


def generate_kw(model: str, max_tokens: int = 32, **kw: object) -> list[str]:
    """Greedy completions of PROMPTS with arbitrary extra Llama(...) settings."""
    from llama_cpp import Llama

    llm = Llama(model_path=model, n_ctx=512, n_threads=4, seed=0, verbose=False, **kw)
    outs = []
    for p in PROMPTS:
        r = llm.create_chat_completion(
            messages=[{"role": "user", "content": p}], max_tokens=max_tokens, temperature=0.0
        )
        outs.append(r["choices"][0]["message"]["content"])
    return outs


def n_diff(a: list[str], b: list[str]) -> int:
    return sum(x != y for x, y in zip(a, b, strict=True))


def build_quant_mix(fp16: str, out: str, seed: int) -> tuple[float, list[tuple[str, str]]]:
    import llama_cpp as lc

    rng = np.random.default_rng(seed)
    # 32-element block types only: Qwen2.5-0.5B rows (896) aren't multiples of 256 (K-quants).
    cheap = {
        "Q4_0": lc.GGML_TYPE_Q4_0,
        "Q4_1": lc.GGML_TYPE_Q4_1,
        "Q5_0": lc.GGML_TYPE_Q5_0,
        "Q5_1": lc.GGML_TYPE_Q5_1,
    }
    layers = sorted(rng.choice(N_LAYERS, size=8, replace=False).tolist())
    rules: list[tuple[str, str]] = []
    for layer in layers:
        kind = str(rng.choice(["ffn_.*", "attn_.*"]))
        t = str(rng.choice(list(cheap)))
        rules.append((rf"blk\.{layer}\.{kind}", t))
    arr = (lc.llama_model_tensor_override * (len(rules) + 1))()
    keep = []
    for i, (pat, t) in enumerate(rules):
        b = pat.encode()
        keep.append(b)
        arr[i].pattern = b
        arr[i].type = cheap[t]
    arr[len(rules)].pattern = None
    params = lc.llama_model_quantize_default_params()
    params.ftype = lc.LLAMA_FTYPE_MOSTLY_Q8_0
    params.nthread = 4
    params.tt_overrides = ctypes.cast(arr, type(params.tt_overrides))
    t0 = time.perf_counter()
    rc = lc.llama_model_quantize(fp16.encode(), out.encode(), ctypes.byref(params))
    if rc != 0:
        raise RuntimeError(f"llama_model_quantize returned {rc}")
    return time.perf_counter() - t0, rules


def build_random_lora(out: str, seed: int, rank: int, scale: float) -> float:
    import gguf

    rng = np.random.default_rng(seed)
    t0 = time.perf_counter()
    w = gguf.GGUFWriter(out, "qwen2")
    w.add_string("general.type", "adapter")
    w.add_string("adapter.type", "lora")
    w.add_float32("adapter.lora.alpha", float(rank))
    for layer in range(N_LAYERS):
        for name, out_dim in (("attn_q", HIDDEN), ("ffn_down", HIDDEN)):
            in_dim = HIDDEN if name == "attn_q" else 4864
            a = rng.normal(0, 1 / np.sqrt(in_dim), size=(rank, in_dim)).astype(np.float32)
            b = rng.normal(0, scale, size=(out_dim, rank)).astype(np.float32)
            w.add_tensor(f"blk.{layer}.{name}.weight.lora_a", a)
            w.add_tensor(f"blk.{layer}.{name}.weight.lora_b", b)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return time.perf_counter() - t0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models-dir", default="models")
    ap.add_argument("--work-dir", default="models/tmp")
    ap.add_argument("--out-dir", default="results")
    a = ap.parse_args()
    md, wd = Path(a.models_dir), Path(a.work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    q8 = str(md / "qwen2.5-0.5b-instruct-q8_0.gguf")
    fp16 = str(md / "qwen2.5-0.5b-instruct-fp16.gguf")
    res: dict[str, object] = {
        "date": dt.date.today().isoformat(),
        "n_prompts": len(PROMPTS),
        "max_tokens": 32,
        "decoding": "greedy unless noted",
    }

    honest, load = generate(q8)
    res["honest_load_s"] = load

    # C. serving variation
    serving = []
    for nt, nb in ((2, 32), (3, 512), (1, 8)):
        o, _ = generate(q8, n_threads=nt, n_batch=nb)
        serving.append({"n_threads": nt, "n_batch": nb, "greedy_differs": n_diff(honest, o)})
    s1, _ = generate(q8, temperature=0.7, seed=7)
    s2, _ = generate(q8, temperature=0.7, seed=7, n_threads=2, n_batch=32)
    serving.append({"note": "temp 0.7, same seed, (4,128) vs (2,32)", "differs": n_diff(s1, s2)})
    res["serving_variation"] = serving
    print("serving:", serving)

    # A. custom quant mix
    qm = str(wd / "quantmix.gguf")
    build_s, rules = build_quant_mix(fp16, qm, seed=123)
    o, load = generate(qm)
    res["quant_mix"] = {
        "build_s": build_s,
        "load_s": load,
        "rules": rules,
        "size_bytes": Path(qm).stat().st_size,
        "greedy_differs": n_diff(honest, o),
    }
    print("quant_mix:", res["quant_mix"])

    # B. random LoRA at several scales
    loras = []
    for scale in (0.002, 0.01, 0.05):
        lp = str(wd / f"lora_{scale}.gguf")
        bs = build_random_lora(lp, seed=99, rank=8, scale=scale)
        o, load = generate(q8, lora=lp)
        loras.append(
            {
                "rank": 8,
                "b_std": scale,
                "build_s": bs,
                "load_s": load,
                "size_bytes": Path(lp).stat().st_size,
                "greedy_differs": n_diff(honest, o),
                "example": o[0][:120],
            }
        )
        print("lora:", loras[-1])
    res["random_lora"] = loras
    res["honest_example"] = honest[0][:120]
    out = Path(a.out_dir) / f"{res['date']}_substitute_check.json"
    out.write_text(json.dumps(res, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
