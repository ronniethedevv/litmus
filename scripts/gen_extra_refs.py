"""Grow the miner reference cache to 32 samples per prompt for the RUT evaluation (D18).
Local claimed model, no adapter, T = T_min, max_tokens = cap. Writes ref_extra.json into
the given banks dir (default models/tmp/banks_full)."""

from __future__ import annotations

import json
import secrets
import sys
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.decoys.engine import LlamaEngine, Route

EXTRA = 28


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "models/tmp/banks_full")
    cfg = LitmusConfig(_env_file=None)
    pool = json.loads((out / "prompts.json").read_text())
    eng = LlamaEngine(
        {"honest": "models/qwen2.5-0.5b-instruct-q8_0.gguf"},
        work_dir="models/tmp/bank_loras",
        n_ctx=512,
    )
    rows = []
    for i, p in enumerate(pool):
        for _ in range(EXTRA):
            c = eng.complete(
                Route("honest"),
                messages=[{"role": "user", "content": p}],
                prompt=None,
                max_tokens=cfg.max_tokens,
                temperature=cfg.t_min,
                top_p=1.0,
                seed=secrets.randbits(31),
            )
            ids = (
                eng._llms["honest"].tokenize(c.text.encode(), add_bos=False, special=False)
                if c.text
                else []
            )
            rows.append({"prompt_idx": i, "tokens": [int(t) for t in ids][:32], "text": c.text})
        print(f"prompt {i + 1}/{len(pool)}", flush=True)
    (out / "ref_extra.json").write_text(
        json.dumps({"kind": "ref", "flash_attn": False, "samples": rows})
    )
    print("done", flush=True)


if __name__ == "__main__":
    main()
