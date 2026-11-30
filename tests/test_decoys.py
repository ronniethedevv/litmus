import pytest
from fastapi.testclient import TestClient

from litmus.decoys.engine import FakeEngine, Route
from litmus.decoys.server import SYSTEM_FINGERPRINT, DecoyFarm, create_decoy_app
from litmus.decoys.substitutes import LoraSpec, derive_quant_mix, derive_quant_mix_rules
from litmus.decoys.variants import route_for, task_rng
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

CLAIMED = "Qwen2.5-0.5B-Instruct-Q8_0"
TOKENS = {
    Variant.HONEST: "honest" + "x" * 20,
    Variant.PERTURBED: "perturb" + "x" * 20,
    Variant.QUANTIZED: "quant" + "x" * 20,
    Variant.OTHER_FAMILY: "other" + "x" * 20,
    Variant.MIXED: "mixed" + "x" * 20,
}


def _entry(variant: Variant, token: str, **kw: object) -> ScheduleEntry:
    extra: dict[str, object] = {} if variant is Variant.HONEST else {"lora_seed": 1000 + len(token)}
    if variant is Variant.MIXED:
        extra["mixed_p"] = 0.3
    return ScheduleEntry(token=token, miner_hotkey="m1", variant=variant, **{**extra, **kw})


def _schedule(entries: list[ScheduleEntry]) -> EpochSchedule:
    return EpochSchedule(
        epoch=1,
        randomness_block=10,
        randomness_block_hash="0x00",
        pi=0.6,
        audited_miners=("m1",),
        honest_flash_attn=False,
        entries=tuple(entries),
    )


def _client(other: bool = True) -> tuple[TestClient, FakeEngine]:
    eng = FakeEngine()
    farm = DecoyFarm(
        eng,
        claimed_model=CLAIMED,
        max_tokens_cap=32,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
        has_other_family=other,
    )
    farm.load_epoch(_schedule([_entry(v, t) for v, t in TOKENS.items()]))
    return TestClient(create_decoy_app(farm)), eng


CHAT = {
    "model": CLAIMED,
    "messages": [{"role": "user", "content": "hi"}],
    "max_tokens": 8,
    "temperature": 0.7,
    "seed": 5,
}


def test_every_variant_answers_chat_and_completions_identically_shaped() -> None:
    client, _ = _client()
    shapes = set()
    for token in TOKENS.values():
        r = client.post(f"/decoy/{token}/v1/chat/completions", json=CHAT)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["object"] == "chat.completion"
        assert body["model"] == CLAIMED
        assert body["system_fingerprint"] == SYSTEM_FINGERPRINT
        assert body["id"].startswith("chatcmpl-") and len(body["id"]) == 9 + 24
        assert body["choices"][0]["message"]["role"] == "assistant"
        u = body["usage"]
        assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
        assert u["completion_tokens"] <= 8
        shapes.add(
            (tuple(sorted(body)), tuple(sorted(body["choices"][0])), r.headers["content-type"])
        )
        c = client.post(
            f"/decoy/{token}/v1/completions", json={"prompt": "Once upon", "max_tokens": 4}
        )
        assert c.status_code == 200 and c.json()["object"] == "text_completion"
        assert c.json()["choices"][0]["text"]
    assert len(shapes) == 1  # no variant-dependent response shape


def test_routes_per_variant() -> None:
    client, eng = _client()
    expected = {
        Variant.HONEST: ("honest", True),  # all-zero adapter
        Variant.PERTURBED: ("honest", True),
        Variant.QUANTIZED: ("quantmix", True),
        Variant.OTHER_FAMILY: ("other", True),
    }
    for v, (base, has_lora) in expected.items():
        eng.calls.clear()
        client.post(f"/decoy/{TOKENS[v]}/v1/chat/completions", json=CHAT)
        (route,) = eng.calls
        assert route.base == base and (route.lora is not None) == has_lora
        assert route.is_honest == (v is Variant.HONEST)


def test_substitutes_answer_differently_from_honest() -> None:
    client, _ = _client()
    text = {
        v: client.post(f"/decoy/{t}/v1/chat/completions", json=CHAT).json()["choices"][0][
            "message"
        ]["content"]
        for v, t in TOKENS.items()
        if v is not Variant.MIXED
    }
    assert len(set(text.values())) == len(text)


def test_mixed_routes_about_p_and_is_reproducible() -> None:
    e = _entry(Variant.MIXED, TOKENS[Variant.MIXED])
    rng = task_rng(e)
    routes = [
        route_for(e, rng, lora_rank=8, perturbed_b_stds=(0.02, 0.05), quantized_b_std=0.002)
        for _ in range(2000)
    ]
    share = sum(not r.is_honest for r in routes) / len(routes)
    assert abs(share - 0.3) < 0.04
    rng2 = task_rng(e)
    assert routes[:50] == [
        route_for(e, rng2, lora_rank=8, perturbed_b_stds=(0.02, 0.05), quantized_b_std=0.002)
        for _ in range(50)
    ]


def test_errors_and_limits() -> None:
    client, _ = _client()
    r = client.post("/decoy/" + "nope" * 5 + "/v1/chat/completions", json=CHAT)
    assert r.status_code == 404 and set(r.json()["error"]) == {"message", "type", "param", "code"}
    r = client.post(
        f"/decoy/{TOKENS[Variant.HONEST]}/v1/chat/completions", json={**CHAT, "stream": True}
    )
    assert r.status_code == 400
    r = client.post(
        f"/decoy/{TOKENS[Variant.HONEST]}/v1/chat/completions",
        json={**CHAT, "n": 3, "max_tokens": 999},
    )
    body = r.json()
    assert len(body["choices"]) == 3
    assert all(c["finish_reason"] == "stop" for c in body["choices"])  # capped at 32
    r = client.post(f"/decoy/{TOKENS[Variant.HONEST]}/v1/chat/completions", json={"messages": []})
    assert r.status_code == 422


def test_load_epoch_rejections() -> None:
    eng = FakeEngine()
    farm = DecoyFarm(
        eng,
        claimed_model=CLAIMED,
        max_tokens_cap=32,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
    )
    with pytest.raises(ValueError, match="other-family"):
        farm.load_epoch(_schedule([_entry(Variant.OTHER_FAMILY, TOKENS[Variant.OTHER_FAMILY])]))
    real = ScheduleEntry(token="real" + "x" * 20, miner_hotkey="m1", real_endpoint=True)
    farm.load_epoch(_schedule([real, _entry(Variant.HONEST, TOKENS[Variant.HONEST])]))
    assert farm.tokens() == {TOKENS[Variant.HONEST]}  # real endpoints are not served here
    with pytest.raises(ValueError):
        route_for(
            real, task_rng(real), lora_rank=8, perturbed_b_stds=(0.02, 0.05), quantized_b_std=0.002
        )


def test_substitutes_differ_every_epoch() -> None:
    assert derive_quant_mix_rules(1) == derive_quant_mix_rules(1)
    assert derive_quant_mix_rules(1) != derive_quant_mix_rules(2)
    assert len(derive_quant_mix_rules(3)) == 8


def test_random_lora_files_differ_by_seed(tmp_path: object) -> None:
    pytest.importorskip("gguf")
    from pathlib import Path

    from litmus.decoys.substitutes import write_random_lora

    d = Path(str(tmp_path))
    files = []
    for seed in (1, 1, 2):
        p = d / f"l{len(files)}.gguf"
        write_random_lora(p, LoraSpec(seed=seed, rank=2, b_std=0.01))
        files.append(p.read_bytes())
    assert files[0] == files[1] and files[0] != files[2]


def test_fake_engine_greedy_ignores_seed() -> None:
    eng = FakeEngine()
    kw = {
        "messages": [{"role": "user", "content": "x"}],
        "prompt": None,
        "max_tokens": 4,
        "top_p": 1.0,
    }
    a = eng.complete(Route("honest"), temperature=0.0, seed=1, **kw)  # type: ignore[arg-type]
    b = eng.complete(Route("honest"), temperature=0.0, seed=2, **kw)  # type: ignore[arg-type]
    c = eng.complete(Route("honest"), temperature=0.7, seed=2, **kw)  # type: ignore[arg-type]
    assert a == b and a != c


def test_d15_ladder_and_quant_mix_base() -> None:
    lad = (0.02, 0.05)
    seen = set()
    for seed in range(20):
        e = ScheduleEntry(
            token="p" * 20, miner_hotkey="m1", variant=Variant.PERTURBED, lora_seed=seed
        )
        r = route_for(e, task_rng(e), lora_rank=8, perturbed_b_stds=lad, quantized_b_std=0.002)
        assert r.lora is not None and r.lora.b_std in lad
        seen.add(r.lora.b_std)
        q = ScheduleEntry(
            token="q" * 20, miner_hotkey="m1", variant=Variant.QUANTIZED, lora_seed=seed
        )
        rq = route_for(q, task_rng(q), lora_rank=8, perturbed_b_stds=lad, quantized_b_std=0.002)
        assert rq.base == "quantmix" and rq.lora is not None and rq.lora.b_std == 0.002
    assert seen == set(lad)  # both rungs used
    bases = {derive_quant_mix(s, ("Q4_0", "Q3_K_M"))[0] for s in range(20)}
    assert bases == {"Q4_0", "Q3_K_M"}
    assert derive_quant_mix(5, ("Q4_0",)) == derive_quant_mix(5, ("Q4_0",))
