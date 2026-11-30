"""Do serving numerics change honest greedy outputs? (P0-T05 follow-up to D1.)

Compares greedy completions of the claimed model under the default settings with
flash-attention on, and with a q8_0 KV cache. Writes results/<date>_serving_numerics.json.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import llama_cpp
from substitute_check import PROMPTS, generate_kw, n_diff

MODEL = "models/qwen2.5-0.5b-instruct-q8_0.gguf"


def main() -> None:
    base = generate_kw(MODEL)
    variants = {
        "flash_attn": {"flash_attn": True},
        "kv_q8_0": {
            "flash_attn": True,
            "type_k": llama_cpp.GGML_TYPE_Q8_0,
            "type_v": llama_cpp.GGML_TYPE_Q8_0,
        },
        "n_ubatch_16": {"n_ubatch": 16},
    }
    res: dict[str, object] = {
        "date": dt.date.today().isoformat(),
        "n_prompts": len(PROMPTS),
        "max_tokens": 32,
        "decoding": "greedy",
        "results": {},
    }
    for name, kw in variants.items():
        try:
            d = n_diff(base, generate_kw(MODEL, **kw))
            res["results"][name] = {
                "settings": {k: str(v) for k, v in kw.items()},  # type: ignore[index]
                "greedy_differs": d,
            }
        except Exception as e:  # report unsupported settings rather than crash
            res["results"][name] = {"error": repr(e)}  # type: ignore[index]
        print(name, res["results"][name])  # type: ignore[index]
    out = Path("results") / f"{res['date']}_serving_numerics.json"
    out.write_text(json.dumps(res, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
