"""D22 check on the real model: every decoy response padded to a common latency target.

Serves honest, perturbed (both ladder rungs) and quantized decoys through the real DecoyFarm
with interleaved requests, and records every request latency plus the overflow rate
(responses that took longer than their target). Writes results/<date>_latency_pad.json; the
simulator draws latencies from these measured distributions.
Run from the repo root: python scripts/latency_pad_check.py
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
import time
from pathlib import Path

from fastapi.testclient import TestClient

from litmus.config import LitmusConfig
from litmus.decoys.engine import LlamaEngine
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.miner.engines.prompts import prompt_pool
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant


def main() -> None:
    cfg = LitmusConfig(_env_file=None)
    wd = Path("models/tmp")
    eng = LlamaEngine(
        {
            "honest": "models/qwen2.5-0.5b-instruct-q8_0.gguf",
            "quantmix": "models/tmp/full_mix_0.gguf",
        },
        work_dir=wd,
        n_ctx=512,
    )
    farm = DecoyFarm(
        eng,
        claimed_model=cfg.claimed_model,
        max_tokens_cap=cfg.max_tokens,
        lora_rank=cfg.lora_rank,
        perturbed_b_stds=cfg.perturbed_b_stds,
        quantized_b_std=cfg.quantized_lora_b_std,
        latency_calibration_requests=8,
        latency_headroom=cfg.latency_headroom,
    )
    conds = {
        "honest": {"variant": Variant.HONEST},
        "perturbed_hard": {"variant": Variant.PERTURBED, "lora_seed": 2},  # 2 % 2 -> b 0.02
        "perturbed_easy": {"variant": Variant.PERTURBED, "lora_seed": 3},  # 3 % 2 -> b 0.05
        "quantized": {"variant": Variant.QUANTIZED, "lora_seed": 4},
    }
    toks = {k: f"{k}_{'z' * 16}" for k in conds}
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
    ntok: dict[str, list[int]] = {k: [] for k in conds}
    for p in prompt_pool(seed=7, size=24):
        for k in conds:  # interleaved, so drift in machine load hits all equally
            t0 = time.perf_counter()
            r = client.post(
                f"/decoy/{toks[k]}/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": p}],
                    "max_tokens": cfg.max_tokens,
                    "temperature": cfg.t_min,
                },
            )
            assert r.status_code == 200, r.text
            lat[k].append(time.perf_counter() - t0)
            ntok[k].append(int(r.json()["usage"]["completion_tokens"]))
    h = statistics.mean(lat["honest"])
    res = {
        "date": dt.date.today().isoformat(),
        "n_requests_per_condition": 24,
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.t_min,
        "latency_headroom": cfg.latency_headroom,
        "calibration_requests": 8,
        "mean_latency_s": {k: statistics.mean(v) for k, v in lat.items()},
        "stdev_latency_s": {k: statistics.stdev(v) for k, v in lat.items()},
        "ratio_to_honest": {k: statistics.mean(v) / h for k, v in lat.items()},
        "overflow_fraction": farm.unmaskable / max(farm.responses, 1),
        "overflow_by_condition": {
            k: farm.overflow_by_token.get(toks[k], 0) / len(lat[k]) for k in conds
        },
        "mean_completion_tokens": {k: statistics.mean(v) for k, v in ntok.items()},
        "mean_latency_per_completion_token_s": {
            k: statistics.mean(t / max(n, 1) for t, n in zip(lat[k], ntok[k], strict=True))
            for k in conds
        },
        "latencies_s": lat,
        "completion_tokens": ntok,
    }
    out = Path("results") / f"{res['date']}_latency_pad.json"
    out.write_text(json.dumps(res, indent=2))
    print(
        json.dumps(
            {
                k: res[k]
                for k in (
                    "ratio_to_honest",
                    "overflow_fraction",
                    "overflow_by_condition",
                    "mean_completion_tokens",
                    "mean_latency_per_completion_token_s",
                )
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
