"""Deep sample banks for repeated-prompt auditing in the simulator (P1-T09).

The main banks hold 2 samples per prompt per decoy instance, too few to simulate a miner
that sends one prompt ~30 times. Here a small prompt subset (REPEAT_PROMPTS) gets 30 samples
per prompt from 10 instances: honest (flash-attention off/on), perturbed LoRA 0.02 x2 and
0.05 x2, and quantized (two production-recipe mixes x 2 LoRAs). Same sampling as the other
banks. Writes models/tmp/banks_repeat/; score with score_banks_rut.py models/tmp/banks_repeat.
"""

from __future__ import annotations

import json
import secrets
import shutil
from pathlib import Path
from typing import Any

from litmus.config import LitmusConfig
from litmus.decoys.engine import LlamaEngine, Route
from litmus.decoys.substitutes import LoraSpec
from litmus.decoys.variants import honest_route

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
OUT = Path("models/tmp/banks_repeat")
REPEAT_PROMPTS = (0, 1, 2, 3)
PER_PROMPT = 30
RANK = 8


def main() -> None:
    cfg = LitmusConfig(_env_file=None)
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copy("models/tmp/banks_full/prompts.json", OUT / "prompts.json")
    pool = json.loads((OUT / "prompts.json").read_text())

    def bank(eng: LlamaEngine, route: Route) -> list[dict[str, Any]]:
        rows = []
        for i in REPEAT_PROMPTS:
            for _ in range(PER_PROMPT):
                c = eng.complete(
                    route,
                    messages=[{"role": "user", "content": pool[i]}],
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
        save(
            f"honest_rep_fa{int(fa)}",
            {"kind": "honest", "flash_attn": fa},
            bank(eng, honest_route(RANK)),
        )
        for b in cfg.perturbed_b_stds:
            seed = secrets.randbits(31)
            save(
                f"perturbed_{b}_rep_fa{int(fa)}",
                {"kind": "perturbed", "b_std": b, "flash_attn": fa, "lora_seed": seed},
                bank(eng, Route("honest", LoraSpec(seed, RANK, b))),
            )
        del eng
    for m in (0, 1):
        eng = LlamaEngine(
            {"honest": Q8, "quantmix": f"models/tmp/full_mix_{m}.gguf"},
            work_dir="models/tmp/bank_loras",
            n_ctx=512,
        )
        for i in range(2):
            seed = secrets.randbits(31)
            save(
                f"quantized_rep_{m}_{i}",
                {
                    "kind": "quantized",
                    "b_std": cfg.quantized_lora_b_std,
                    "flash_attn": False,
                    "lora_seed": seed,
                },
                bank(eng, Route("quantmix", LoraSpec(seed, RANK, cfg.quantized_lora_b_std))),
            )
        del eng
    print("done", flush=True)


if __name__ == "__main__":
    main()
