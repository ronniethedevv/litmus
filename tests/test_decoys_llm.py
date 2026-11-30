"""Integration test with the real model (P1-T03). Needs `.[llm]` and scripts/fetch_models.sh
--with-fp16. Skipped only when those are absent; it ran on 2026-11-30 (see PROGRESS.md)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

MODELS = Path("models")
Q8 = MODELS / "qwen2.5-0.5b-instruct-q8_0.gguf"
FP16 = MODELS / "qwen2.5-0.5b-instruct-fp16.gguf"

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not (Q8.exists() and FP16.exists()), reason="model files not present"),
]

PROMPTS = [
    "Explain why the sky is blue in one sentence.",
    "List three uses of a paperclip.",
    "Describe the smell of rain.",
    "What does a compiler do?",
]


def test_real_decoys_answer_and_substitutes_differ(tmp_path: Path) -> None:
    pytest.importorskip("llama_cpp")
    from litmus.decoys.engine import LlamaEngine
    from litmus.decoys.server import DecoyFarm, create_decoy_app
    from litmus.decoys.substitutes import build_quant_mix, derive_quant_mix_rules

    mix = tmp_path / "mix.gguf"
    build_quant_mix(str(FP16), str(mix), derive_quant_mix_rules(42))
    eng = LlamaEngine({"honest": str(Q8), "quantmix": str(mix)}, work_dir=tmp_path, n_ctx=512)
    farm = DecoyFarm(
        eng,
        claimed_model="Qwen2.5-0.5B-Instruct-Q8_0",
        max_tokens_cap=24,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
    )
    toks = {
        v: f"{v.value}_{'t' * 20}"
        for v in (Variant.HONEST, Variant.PERTURBED, Variant.QUANTIZED, Variant.MIXED)
    }
    entries = [
        ScheduleEntry(token=toks[Variant.HONEST], miner_hotkey="m", variant=Variant.HONEST),
        ScheduleEntry(
            token=toks[Variant.PERTURBED], miner_hotkey="m", variant=Variant.PERTURBED, lora_seed=7
        ),
        ScheduleEntry(
            token=toks[Variant.QUANTIZED], miner_hotkey="m", variant=Variant.QUANTIZED, lora_seed=8
        ),
        ScheduleEntry(
            token=toks[Variant.MIXED],
            miner_hotkey="m",
            variant=Variant.MIXED,
            mixed_p=0.5,
            lora_seed=9,
        ),
    ]
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m",),
            honest_flash_attn=False,
            entries=tuple(entries),
        )
    )
    client = TestClient(create_decoy_app(farm))

    def greedy(v: Variant) -> list[str]:
        out = []
        for p in PROMPTS:
            r = client.post(
                f"/decoy/{toks[v]}/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": p}],
                    "max_tokens": 24,
                    "temperature": 0.0,
                },
            )
            assert r.status_code == 200, r.text
            out.append(r.json()["choices"][0]["message"]["content"])
        return out

    honest = greedy(Variant.HONEST)
    assert all(honest)
    assert greedy(Variant.HONEST) == honest  # adapter swaps leave no stale state
    for v in (Variant.PERTURBED, Variant.QUANTIZED):
        sub = greedy(v)
        assert all(sub)
        assert sum(a != b for a, b in zip(honest, sub, strict=True)) >= 1
    assert all(greedy(Variant.MIXED))
    assert greedy(Variant.HONEST) == honest
    c = client.post(
        f"/decoy/{toks[Variant.HONEST]}/v1/completions",
        json={"prompt": "The capital of France is", "max_tokens": 8},
    )
    assert c.status_code == 200 and c.json()["choices"][0]["text"]


def test_claimed_tokenizer_counts_tokens() -> None:
    pytest.importorskip("llama_cpp")
    from litmus.gateway.tokens import claimed_tokenizer

    count = claimed_tokenizer(str(Q8))
    assert count("") == 0
    assert 1 <= count("Hello") <= 2
    assert count("Hello world, how are you today?") > count("Hello")


def test_row13_exact_match_is_impossible_through_the_gateway(tmp_path: Path) -> None:
    """§6 row 13 (Gate 1 review C1): a miner asking for greedy decoding (temperature 0,
    top_p ~ 0) still gets sampled output, so it can't exact-match a cached local copy."""
    pytest.importorskip("llama_cpp")
    import asyncio

    import httpx
    from llama_cpp import Llama

    from litmus.decoys.engine import LlamaEngine
    from litmus.decoys.server import DecoyFarm, create_decoy_app
    from litmus.gateway.router import Gateway, GatewayConfig, Route, Upstream, create_gateway_app

    eng = LlamaEngine({"honest": str(Q8)}, work_dir=tmp_path, n_ctx=512)
    farm = DecoyFarm(
        eng,
        claimed_model="m",
        max_tokens_cap=24,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
        latency_calibration_requests=1,
    )
    tok = "honest_" + "g" * 20
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m",),
            honest_flash_attn=False,
            entries=(ScheduleEntry(token=tok, miner_hotkey="m", variant=Variant.HONEST),),
        )
    )
    gw = Gateway(
        cfg=GatewayConfig(claimed_model="m", t_min=0.7, max_tokens_cap=24, max_prompt_tokens=512),
        count_tokens=lambda s: len(s.split()),
        decoy_client=httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_decoy_app(farm)),
            base_url="http://farm",
            timeout=600,
        ),
        real_client=httpx.AsyncClient(),
    )
    gw.load_epoch({"pub": Route("m", Upstream("decoy", tok), 30)})
    local = Llama(model_path=str(Q8), n_ctx=512, n_threads=4, verbose=False)
    greedy_body = {"max_tokens": 24, "temperature": 0.0, "top_p": 1e-6, "top_k": 1, "seed": 1}

    async def ask(p: str) -> str:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_gateway_app(gw)),
            base_url="http://gw",
            timeout=600,
        ) as c:
            r = await c.post(
                "/e/pub/v1/chat/completions",
                json={**greedy_body, "messages": [{"role": "user", "content": p}]},
            )
            return str(r.json()["choices"][0]["message"]["content"])

    matches = 0
    for p in PROMPTS:
        mine = local.create_chat_completion(
            messages=[{"role": "user", "content": p}], max_tokens=24, temperature=0.0
        )
        cached = mine["choices"][0]["message"]["content"]
        got = [asyncio.run(ask(p)) for _ in range(2)]
        matches += sum(g == cached for g in got)
    assert matches <= 1  # sampled at T >= 0.7, top_p = 1: greedy matches are rare


def test_live_auditor_scores_real_model_text(tmp_path: Path) -> None:
    """Real scoring path of the live miner: RefCache.with_scores + text_scorer + LiveAuditor."""
    pytest.importorskip("llama_cpp")
    import asyncio
    import random as _r

    from litmus.miner.engines.calibrate import Calibration
    from litmus.miner.engines.live import LiveAuditor, text_scorer
    from litmus.miner.engines.loglik import LoglikScorer
    from litmus.miner.engines.ref_cache import RefCache
    from litmus.protocol import AuditTask

    scorer = LoglikScorer(str(Q8), temperature=0.7)
    prompts = PROMPTS
    cache = RefCache(prompts=prompts, temperature=0.7, max_tokens=24)
    rng = _r.Random(0)
    cache.samples = {
        p: [[rng.randrange(1000, 5000) for _ in range(8)] for _ in range(4)] for p in prompts
    }
    cache.with_scores(scorer.score)
    assert all(len(v) == 4 and all(x < 0 for x in v) for v in cache.ll.values())
    score = text_scorer(scorer)
    fluent = score(prompts[0], "The sky looks blue because air scatters blue light most.")
    garbage = score(prompts[0], "zx qq lighthouse banana 77 ##")
    assert fluent > garbage  # fluent text is more likely under the model

    async def q(prompt: str) -> str:
        return "The sky looks blue because air scatters blue light most."

    aud = LiveAuditor(cache, score, Calibration(a=-1.9, b=1.16), burst_limit=4, m=4, seed=0)
    task = AuditTask(
        token="t" * 20, endpoint_url="http://x", claimed_model="m", budget_b=4, max_tokens=24
    )

    async def no_sleep(s: float) -> None:
        return None

    v = asyncio.run(aud.audit(task, q, window_s=600, sleep=no_sleep, clock=lambda: 0.0))
    assert v.n_queries == 4 and 0.0 <= v.p_substituted <= 1.0
