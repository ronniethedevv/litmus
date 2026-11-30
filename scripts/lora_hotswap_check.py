"""Can one loaded model serve many per-task LoRAs by hot-swapping? (P1-T03 risk check, D10)

For 3 random LoRAs, compares greedy outputs from (a) a separate Llama instance per adapter
(lora_path) with (b) one shared instance that switches adapters per request via
llama_set_adapters_lora. Also times a swap and checks that "no adapter" returns honest output.
Writes results/<date>_lora_hotswap.json. Run from the repo root:
  PYTHONPATH=scripts python scripts/lora_hotswap_check.py
"""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import time
from pathlib import Path

import llama_cpp as lc
from llama_cpp import Llama
from substitute_check import PROMPTS, build_random_lora, n_diff

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
WD = Path("models/tmp")
PROMPTS_USED = PROMPTS[:6]


def greedy(llm: Llama) -> list[str]:
    outs = []
    for p in PROMPTS_USED:
        llm.reset()  # never reuse KV computed under a different adapter
        r = llm.create_chat_completion(
            messages=[{"role": "user", "content": p}], max_tokens=32, temperature=0.0
        )
        outs.append(r["choices"][0]["message"]["content"])
    return outs


def set_adapter(llm: Llama, adapter: object | None) -> float:
    t0 = time.perf_counter()
    ctx = llm.ctx
    if adapter is None:
        rc = lc.llama_set_adapters_lora(ctx, None, 0, None)
    else:
        arr = (lc.llama_adapter_lora_p_ctypes * 1)(adapter)
        scales = (ctypes.c_float * 1)(1.0)
        rc = lc.llama_set_adapters_lora(ctx, arr, 1, scales)
    if rc != 0:
        raise RuntimeError(f"llama_set_adapters_lora returned {rc}")
    llm.reset()
    return time.perf_counter() - t0


def main() -> None:
    WD.mkdir(parents=True, exist_ok=True)
    paths = []
    for seed in (1, 2, 3):
        p = WD / f"hs_lora_{seed}.gguf"
        build_random_lora(str(p), seed=seed, rank=8, scale=0.01)
        paths.append(str(p))
    separate = [
        greedy(Llama(model_path=Q8, n_ctx=512, n_threads=4, lora_path=p, verbose=False))
        for p in paths
    ]
    honest_sep = greedy(Llama(model_path=Q8, n_ctx=512, n_threads=4, verbose=False))

    shared = Llama(model_path=Q8, n_ctx=512, n_threads=4, verbose=False)
    adapters = [lc.llama_adapter_lora_init(shared.model, p.encode()) for p in paths]
    assert all(adapters), "adapter init failed"
    swap_s, results = [], []
    # interleave: A, B, none, C, A again to catch stale state
    order = [0, 1, None, 2, 0]
    for k in order:
        swap_s.append(set_adapter(shared, None if k is None else adapters[k]))
        out = greedy(shared)
        ref = honest_sep if k is None else separate[k]
        results.append(
            {
                "adapter": "none" if k is None else f"lora_{k + 1}",
                "prompts_differ_from_separate_instance": n_diff(out, ref),
            }
        )
    res = {
        "date": dt.date.today().isoformat(),
        "n_prompts": len(PROMPTS_USED),
        "max_tokens": 32,
        "decoding": "greedy",
        "lora": {"rank": 8, "b_std": 0.01},
        "adapters_differ_from_each_other": [
            n_diff(separate[0], separate[1]),
            n_diff(separate[1], separate[2]),
        ],
        "results": results,
        "max_swap_s": max(swap_s),
    }
    out = Path("results") / f"{res['date']}_lora_hotswap.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
