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
