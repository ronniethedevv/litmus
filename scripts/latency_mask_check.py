"""Latency masking on the real model (P1-T04; §6 row 7).

Serves honest, perturbed (LoRA) and quantized (quant mix + LoRA) decoys, each unmasked and
masked, with the real LlamaEngine. Measures mean request latency over the same prompts and
reports each condition's ratio to honest. Writes results/<date>_latency_mask.json.
Run from the repo root: python scripts/latency_mask_check.py
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
import time
from pathlib import Path

from fastapi.testclient import TestClient

from litmus.decoys.engine import LlamaEngine
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.decoys.substitutes import build_quant_mix, derive_quant_mix_rules
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

PROMPTS = [
    f"Write one sentence about topic number {i}: " + t
    for i, t in enumerate(
        [
            "rivers",
            "mountains",
            "bread",
            "trains",
            "music",
            "bees",
            "clocks",
            "glass",
            "salt",
            "maps",
            "kites",
            "snow",
            "ink",
            "moss",
            "bells",
            "wool",
        ]
    )
]


def main() -> None:
    wd = Path("models/tmp")
    wd.mkdir(parents=True, exist_ok=True)
    mix = wd / "latency_mix.gguf"
    if not mix.exists():
        build_quant_mix(
            "models/qwen2.5-0.5b-instruct-fp16.gguf", str(mix), derive_quant_mix_rules(77)
        )
    eng = LlamaEngine(
        {"honest": "models/qwen2.5-0.5b-instruct-q8_0.gguf", "quantmix": str(mix)},
        work_dir=wd,
        n_ctx=512,
    )
    farm = DecoyFarm(
        eng,
        claimed_model="Qwen2.5-0.5B-Instruct-Q8_0",
        max_tokens_cap=32,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
        latency_calibration_requests=8,
    )
    conds = {
        "honest": dict(variant=Variant.HONEST),
        "perturbed": dict(variant=Variant.PERTURBED, lora_seed=1),
        "perturbed_masked": dict(variant=Variant.PERTURBED, lora_seed=2, latency_masked=True),
        "quantized": dict(variant=Variant.QUANTIZED, lora_seed=3),
        "quantized_masked": dict(variant=Variant.QUANTIZED, lora_seed=4, latency_masked=True),
    }
    toks = {k: f"{k}_{'z' * 20}" for k in conds}
    entries = tuple(
        ScheduleEntry(token=toks[k], miner_hotkey="m", **v)  # type: ignore[arg-type]
        for k, v in conds.items()
    )
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m",),
            honest_flash_attn=False,
            entries=entries,
        )
    )
    client = TestClient(create_decoy_app(farm))
    lat: dict[str, list[float]] = {k: [] for k in conds}
    # interleave conditions so drift in machine load affects all equally
    for p in PROMPTS:
        for k in conds:
            t0 = time.perf_counter()
            r = client.post(
                f"/decoy/{toks[k]}/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": p}],
                    "max_tokens": 32,
                    "temperature": 0.7,
                },
            )
            assert r.status_code == 200, r.text
            lat[k].append(time.perf_counter() - t0)
    honest = statistics.mean(lat["honest"])
    res = {
        "date": dt.date.today().isoformat(),
        "n_requests_per_condition": len(PROMPTS),
        "max_tokens": 32,
        "temperature": 0.7,
        "calibration_requests": 8,
        "mean_latency_s": {k: statistics.mean(v) for k, v in lat.items()},
        "stdev_latency_s": {k: statistics.stdev(v) for k, v in lat.items()},
        "ratio_to_honest": {k: statistics.mean(v) / honest for k, v in lat.items()},
        "unmaskable_responses": farm.unmaskable,
    }
    out = Path("results") / f"{res['date']}_latency_mask.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
