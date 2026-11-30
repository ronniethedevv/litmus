"""P1-T06 leak test: can a classifier tell variants apart from fields that are constant by
design? Runs the real gateway in front of the decoy farm (real model by default) plus mock
"real endpoint" upstreams that return provider-specific fields.

  python scripts/leak_test.py                 # real model (needs .[llm] + models/)
  python scripts/leak_test.py --engine fake   # fast, no model files

Writes results/<date>_leak_test[_fake].json with the configuration used.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import random
import time
from pathlib import Path
from typing import Any

import httpx

from litmus.config import LitmusConfig
from litmus.decoys.engine import FakeEngine
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.gateway.router import (
    Gateway,
    GatewayConfig,
    Route,
    Upstream,
    create_gateway_app,
    mint_token,
)
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant
from litmus.sim.leak import Sample, analyse, collect

PROMPTS = [
    "Name a fruit.",
    "What is two plus two?",
    "Say something kind.",
    "Give a one-word colour.",
]


def real_upstream(request: httpx.Request) -> httpx.Response:
    """A provider-style upstream with its own ids, headers, model names and usage."""
    return httpx.Response(
        200,
        headers={"x-request-id": mint_token(), "openai-processing-ms": "41", "server": "acme"},
        json={
            "id": "gen-" + mint_token(),
            "object": "chat.completion",
            "provider": "Acme",
            "model": "acme/qwen2.5-0.5b-instruct:fp8",
            "system_fingerprint": "fp_acme_77",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "eos",
                    "message": {"role": "assistant", "content": "Apple.", "refusal": None},
                }
            ],
            "usage": {"prompt_tokens": 17, "completion_tokens": 3, "cost": 0.00001},
        },
    )


def build(
    cfg: LitmusConfig, rng: random.Random, n_decoys: int, n_real: int
) -> tuple[EpochSchedule, list[tuple[str, str]]]:
    mix = cfg.effective_variant_mix()
    names, weights = list(mix), list(mix.values())
    entries, toks = [], []
    for i in range(n_decoys):
        tok = mint_token()
        if rng.random() < 0.6:
            v = Variant(rng.choices(names, weights)[0])
            kw: dict[str, Any] = {
                "lora_seed": rng.randrange(2**31),
                "latency_masked": rng.random() < cfg.latency_masked_share,
            }
            if v is Variant.MIXED:
                kw["mixed_p"] = rng.choice(cfg.mixed_p)
        else:
            v, kw = Variant.HONEST, {}
        entries.append(
            ScheduleEntry(token=f"farm{i:04d}" + "x" * 16, miner_hotkey="m", variant=v, **kw)
        )
        toks.append((tok, f"farm{i:04d}" + "x" * 16))
    for _ in range(n_real):
        toks.append((mint_token(), "REAL"))
    sched = EpochSchedule(
        epoch=1,
        randomness_block=1,
        randomness_block_hash="0x",
        pi=0.6,
        audited_miners=("m",),
        honest_flash_attn=False,
        entries=tuple(entries),
    )
    return sched, toks


async def run(engine_kind: str, n_decoys: int, n_real: int, seed: int) -> dict[str, Any]:
    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    rng = random.Random(seed)
    sched, toks = build(cfg, rng, n_decoys, n_real)
    budget = 4
    max_tokens = 8
    if engine_kind == "llama":
        from litmus.decoys.engine import LlamaEngine
        from litmus.decoys.substitutes import build_quant_mix, derive_quant_mix_rules
        from litmus.gateway.tokens import claimed_tokenizer

        wd = Path("models/tmp")
        wd.mkdir(parents=True, exist_ok=True)
        mix = wd / "leak_mix.gguf"
        if not mix.exists():
            build_quant_mix(
                "models/qwen2.5-0.5b-instruct-fp16.gguf", str(mix), derive_quant_mix_rules(seed)
            )
        q8 = "models/qwen2.5-0.5b-instruct-q8_0.gguf"
        engine: Any = LlamaEngine({"honest": q8, "quantmix": str(mix)}, work_dir=wd, n_ctx=1024)
        count = claimed_tokenizer(q8)
    else:
        engine = FakeEngine()
        count = lambda s: len(s.split())  # noqa: E731
    farm = DecoyFarm(
        engine,
        claimed_model=cfg.claimed_model,
        max_tokens_cap=cfg.max_tokens,
        lora_rank=cfg.lora_rank,
        perturbed_b_stds=cfg.perturbed_b_stds,
        quantized_b_std=cfg.quantized_lora_b_std,
        evader_burst_threshold=cfg.evader_burst_threshold(),
    )
    farm.load_epoch(sched)
    gw = Gateway(
        cfg=GatewayConfig(
            claimed_model=cfg.claimed_model,
            t_min=cfg.t_min,
            max_tokens_cap=cfg.max_tokens,
            max_prompt_tokens=cfg.max_prompt_tokens,
        ),
        count_tokens=count,
        decoy_client=httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_decoy_app(farm)),
            base_url="http://farm",
            timeout=600,
        ),
        real_client=httpx.AsyncClient(transport=httpx.MockTransport(real_upstream)),
    )
    by_farm = {e.token: e for e in sched.entries}
    routes, endpoints = {}, []
    for tok, farm_tok in toks:
        if farm_tok == "REAL":
            routes[tok] = Route(
                "m", Upstream("real", "http://acme.example/v1", "acme-qwen"), budget
            )
            endpoints.append((tok, {"label": "real", "variant": "real", "source": "real"}))
        else:
            e = by_farm[farm_tok]
            routes[tok] = Route("m", Upstream("decoy", farm_tok), budget)
            assert e.variant is not None
            variant = e.variant.value + ("+masked" if e.latency_masked else "")
            endpoints.append((tok, {"label": e.label, "variant": variant, "source": "decoy"}))
    gw.load_epoch(routes)
    rng.shuffle(endpoints)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_gateway_app(gw)), base_url="http://gw", timeout=600
    ) as client:
        rows = await collect(
            client,
            endpoints,
            PROMPTS,
            budget=budget,
            long_prompt="word " * (cfg.max_prompt_tokens + 50),
            max_tokens=max_tokens,
            clock=time.time,
        )
    kinds = sorted({k for _, k, _, _ in rows})
    assert kinds == ["e400", "e413", "e429", "ok"], kinds

    def samples(target: str, decoys_only: bool) -> list[Sample]:
        return [
            Sample(tok, kind, f, t[target])
            for tok, kind, f, t in rows
            if not (decoys_only and t["source"] == "real")
        ]

    return {
        "date": dt.date.today().isoformat(),
        "engine": engine_kind,
        "config": {
            "seed": seed,
            "n_decoy_endpoints": n_decoys,
            "n_real_endpoints": n_real,
            "requests_per_endpoint": {"ok": budget, "e400": 1, "e413": 1, "e429": 1},
            "max_tokens": max_tokens,
            "pi": 0.6,
            "variant_mix": cfg.effective_variant_mix(),
            "latency_masked_share": cfg.latency_masked_share,
            "folds": 5,
            "transport": "in-process ASGI (app-level headers; no uvicorn server header)",
        },
        "excluded_by_design": ["completion text", "completion length", "finish_reason", "latency"],
        "label_honest_vs_substituted": analyse(samples("label", True)),
        "variant_multiclass": analyse(samples("variant", True)),
        "decoy_vs_real": analyse(samples("source", False)),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["llama", "fake"], default="llama")
    ap.add_argument("--decoys", type=int, default=40)
    ap.add_argument("--real", type=int, default=10)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--out-dir", default="results")
    a = ap.parse_args()
    res = asyncio.run(run(a.engine, a.decoys, a.real, a.seed))
    suffix = "" if a.engine == "llama" else "_fake"
    out = Path(a.out_dir) / f"{res['date']}_leak_test{suffix}.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    for k in ("label_honest_vs_substituted", "variant_multiclass", "decoy_vs_real"):
        b = res[k]["best"]
        print(
            f"{k}: n={res[k]['n_samples']} chance={res[k]['chance_accuracy']:.3f} "
            f"best={b['feature']} acc={b['accuracy']:.3f} CI={b['wilson95']} "
            f"p={b['p_value_vs_chance']:.3f}"
        )
    print("wrote", out)


if __name__ == "__main__":
    main()
