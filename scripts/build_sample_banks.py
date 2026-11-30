"""Generate real-model sample banks for the reference-miner evaluation (P1-T07).

One bank per decoy instance: each answers the same prompt pool twice at the gateway's sampling
settings (temperature 0.7 = T_min, max_tokens 32, secret per-request seeds). Plus the
miner's reference cache (local claimed model, no adapter, 4 samples per prompt).
Banks go to models/tmp/banks/ (large, not committed); the evaluation script reads them.

  python scripts/build_sample_banks.py
"""

from __future__ import annotations

import json
import secrets
import time
from pathlib import Path
from typing import Any

from litmus.decoys.engine import LlamaEngine, Route
from litmus.decoys.substitutes import LoraSpec, build_quant_mix, derive_quant_mix_rules
from litmus.decoys.variants import honest_route
from litmus.miner.engines.prompts import prompt_pool

Q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
FP16 = "models/qwen2.5-0.5b-instruct-fp16.gguf"
OUT = Path("models/tmp/banks")
N_PROMPTS = 60
REF_PER_PROMPT = 4
PER_PROMPT = 2
B_STDS = (0.002, 0.005, 0.01)
QUANT_B_STD = 0.002
RANK = 8


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    pool = prompt_pool(seed=0, size=N_PROMPTS)
    (OUT / "prompts.json").write_text(json.dumps(pool))
    t_start = time.time()
    done = 0

    def bank(engine: LlamaEngine, route: Route, per_prompt: int) -> list[dict[str, Any]]:
        nonlocal done
        rows = []
        for i, p in enumerate(pool):
            for _ in range(per_prompt):
                c = engine.complete(
                    route,
                    messages=[{"role": "user", "content": p}],
                    prompt=None,
                    max_tokens=32,
                    temperature=0.7,
                    top_p=1.0,
                    seed=secrets.randbits(31),
                )
                ids = (
                    engine._llms[route.base].tokenize(c.text.encode(), add_bos=False, special=False)
                    if c.text
                    else []
                )
                rows.append(
                    {
                        "prompt_idx": i,
                        "tokens": [int(t) for t in ids][:32],
                        "n_tokens": c.completion_tokens,
                        "text": c.text,
                    }
                )
                done += 1
        rate = done / (time.time() - t_start)
        print(f"{done} samples, {rate:.2f}/s", flush=True)
        return rows

    def save(name: str, meta: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        (OUT / f"{name}.json").write_text(json.dumps({**meta, "samples": rows}))

    for fa in (False, True):
        mix = Path(f"models/tmp/bank_mix_fa{int(fa)}.gguf")
        if not mix.exists():
            build_quant_mix(FP16, str(mix), derive_quant_mix_rules(1000 + int(fa)))
        eng = LlamaEngine(
            {"honest": Q8, "quantmix": str(mix)},
            work_dir="models/tmp/bank_loras",
            n_ctx=512,
            flash_attn=fa,
        )
        if not fa:
            ref = bank(eng, Route("honest"), REF_PER_PROMPT)
            save("ref", {"kind": "ref", "flash_attn": fa}, ref)
        for i in range(5):
            save(
                f"honest_fa{int(fa)}_{i}",
                {"kind": "honest", "flash_attn": fa},
                bank(eng, honest_route(RANK), PER_PROMPT),
            )
        for b in B_STDS:
            for i in range(2):
                seed = secrets.randbits(31)
                save(
                    f"perturbed_{b}_fa{int(fa)}_{i}",
                    {"kind": "perturbed", "b_std": b, "flash_attn": fa, "lora_seed": seed},
                    bank(eng, Route("honest", LoraSpec(seed, RANK, b)), PER_PROMPT),
                )
        for i in range(2):
            seed = secrets.randbits(31)
            save(
                f"quantized_fa{int(fa)}_{i}",
                {"kind": "quantized", "b_std": QUANT_B_STD, "flash_attn": fa, "lora_seed": seed},
                bank(eng, Route("quantmix", LoraSpec(seed, RANK, QUANT_B_STD)), PER_PROMPT),
            )
        del eng
    print("done", flush=True)


if __name__ == "__main__":
    main()
