"""Does an all-zero LoRA leave honest outputs unchanged? (P1-T04 follow-up.)

Compares greedy outputs of the claimed model with no adapter vs with a rank-8 LoRA whose B
matrices are zero (delta exactly 0), and times both. Writes results/<date>_zero_lora.json.
Run from the repo root: PYTHONPATH=scripts python scripts/zero_lora_check.py
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
import time
from pathlib import Path

from llama_cpp import Llama
from substitute_check import PROMPTS, n_diff

from litmus.decoys.substitutes import LoraSpec, write_random_lora

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"


def run(**kw: object) -> tuple[list[str], list[float]]:
    llm = Llama(model_path=Q8, n_ctx=512, n_threads=4, verbose=False, **kw)
    outs, ts = [], []
    for p in PROMPTS:
        llm.reset()
        t0 = time.perf_counter()
        r = llm.create_chat_completion(
            messages=[{"role": "user", "content": p}], max_tokens=32, temperature=0.0
        )
        ts.append(time.perf_counter() - t0)
        outs.append(r["choices"][0]["message"]["content"])
    return outs, ts


def main() -> None:
    wd = Path("models/tmp")
    wd.mkdir(parents=True, exist_ok=True)
    zero, rnd = wd / "zero_lora.gguf", wd / "rand_lora.gguf"
    write_random_lora(zero, LoraSpec(seed=5, rank=8, b_std=0.0))
    write_random_lora(rnd, LoraSpec(seed=5, rank=8, b_std=0.01))
    base_o, base_t = run()
    zero_o, zero_t = run(lora_path=str(zero))
    rnd_o, rnd_t = run(lora_path=str(rnd))
    res = {
        "date": dt.date.today().isoformat(),
        "n_prompts": len(PROMPTS),
        "max_tokens": 32,
        "decoding": "greedy",
        "zero_lora_vs_none_prompts_differ": n_diff(base_o, zero_o),
        "random_lora_vs_none_prompts_differ": n_diff(base_o, rnd_o),
        "mean_latency_s": {
            "none": statistics.mean(base_t),
            "zero_lora": statistics.mean(zero_t),
            "random_lora": statistics.mean(rnd_t),
        },
    }
    out = Path("results") / f"{res['date']}_zero_lora.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
