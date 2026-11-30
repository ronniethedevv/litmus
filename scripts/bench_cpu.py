"""CPU throughput benchmark for decoy sizing (P0-T05, decision D4).

Measures generation speed of a GGUF model with llama-cpp-python:
  1. one process, varying n_threads
  2. P parallel processes with 1 thread each (aggregate throughput)
Writes results/<date>_bench_cpu.json with the machine info and config.

Usage: python scripts/bench_cpu.py --model models/qwen2.5-0.5b-instruct-q8_0.gguf
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import multiprocessing as mp
import os
import platform
import time
from pathlib import Path

PROMPTS = [
    "Explain why the sky is blue in two sentences.",
    "Write a short poem about a lighthouse.",
    "List three uses of a paperclip.",
    "What is the capital of Australia and why was it chosen?",
    "Summarise the plot of a heist movie you invent.",
    "Give a tip for learning a new language.",
    "Describe the smell of rain.",
    "How do you boil an egg?",
]


def _run(model: str, n_threads: int, n_req: int, max_tokens: int, seed: int) -> dict[str, float]:
    from llama_cpp import Llama

    t0 = time.perf_counter()
    llm = Llama(
        model_path=model, n_ctx=512, n_threads=n_threads, n_batch=128, seed=seed, verbose=False
    )
    load_s = time.perf_counter() - t0
    gen_tokens = 0
    prompt_tokens = 0
    lat: list[float] = []
    t1 = time.perf_counter()
    for i in range(n_req):
        s = time.perf_counter()
        out = llm.create_chat_completion(
            messages=[{"role": "user", "content": PROMPTS[(i + seed) % len(PROMPTS)]}],
            max_tokens=max_tokens,
            temperature=0.7,
            seed=seed + i,
        )
        lat.append(time.perf_counter() - s)
        gen_tokens += out["usage"]["completion_tokens"]
        prompt_tokens += out["usage"]["prompt_tokens"]
    wall = time.perf_counter() - t1
    return {
        "load_s": load_s,
        "wall_s": wall,
        "requests": n_req,
        "gen_tokens": gen_tokens,
        "prompt_tokens": prompt_tokens,
        "mean_latency_s": sum(lat) / len(lat),
    }


def _worker(args: tuple[str, int, int, int, int]) -> dict[str, float]:
    return _run(*args)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--requests", type=int, default=8)
    ap.add_argument("--max-tokens", type=int, default=64)
    ap.add_argument("--out-dir", default="results")
    a = ap.parse_args()
    ncpu = os.cpu_count() or 1
    res: dict[str, object] = {
        "date": dt.date.today().isoformat(),
        "model": Path(a.model).name,
        "machine": {
            "cpu_count": ncpu,
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "config": {
            "requests_per_run": a.requests,
            "max_tokens": a.max_tokens,
            "temperature": 0.7,
            "n_ctx": 512,
            "n_batch": 128,
        },
        "single_process": [],
        "parallel_1thread": {},
    }
    for nt in sorted({1, 2, ncpu}):
        r = _run(a.model, nt, a.requests, a.max_tokens, seed=1)
        r["n_threads"] = nt
        r["gen_tok_per_s"] = r["gen_tokens"] / r["wall_s"]
        r["req_per_s"] = r["requests"] / r["wall_s"]
        res["single_process"].append(r)  # type: ignore[union-attr]
        print(f"threads={nt}: {r['gen_tok_per_s']:.1f} gen tok/s, {r['req_per_s']:.2f} req/s")
    with mp.get_context("spawn").Pool(ncpu) as pool:
        t0 = time.perf_counter()
        outs = pool.map(_worker, [(a.model, 1, a.requests, a.max_tokens, s) for s in range(ncpu)])
        # wall measured over generation only (exclude model load)
        wall = max(o["wall_s"] for o in outs)
        total = time.perf_counter() - t0
    gen = sum(o["gen_tokens"] for o in outs)
    req = sum(o["requests"] for o in outs)
    res["parallel_1thread"] = {
        "processes": ncpu,
        "gen_tokens": gen,
        "requests": req,
        "gen_wall_s": wall,
        "total_wall_s": total,
        "gen_tok_per_s": gen / wall,
        "req_per_s": req / wall,
    }
    print(f"{ncpu} procs x 1 thread: {gen / wall:.1f} gen tok/s, {req / wall:.2f} req/s")
    out = Path(a.out_dir) / f"{res['date']}_bench_cpu_mt{a.max_tokens}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
