import asyncio
import json
from typing import Any

import httpx
import pytest

from litmus.config import LitmusConfig
from litmus.decoys.engine import FakeEngine
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.gateway.normalize import SYSTEM_FINGERPRINT
from litmus.gateway.router import (
    Gateway,
    GatewayConfig,
    Route,
    Upstream,
    create_gateway_app,
    mint_token,
)
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

CFG = LitmusConfig(_env_file=None)
CLAIMED = CFG.claimed_model


def words(text: str) -> int:
    return len(text.split())


def gw_cfg() -> GatewayConfig:
    return GatewayConfig(
        claimed_model=CLAIMED,
        t_min=CFG.t_min,
        max_tokens_cap=CFG.max_tokens,
        max_prompt_tokens=CFG.max_prompt_tokens,
    )


def _farm_app() -> Any:
    farm = DecoyFarm(
        FakeEngine(),
        claimed_model="leaky-internal-name",
        max_tokens_cap=32,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
    )
    entries = (
        ScheduleEntry(token="honest" + "h" * 20, miner_hotkey="m1", variant=Variant.HONEST),
        ScheduleEntry(
            token="quant" + "q" * 20, miner_hotkey="m1", variant=Variant.QUANTIZED, lora_seed=3
        ),
    )
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m1",),
            honest_flash_attn=False,
            entries=entries,
        )
    )
    return create_decoy_app(farm)


def _gateway(
    decoy_transport: httpx.AsyncBaseTransport | None = None,
    real_transport: httpx.AsyncBaseTransport | None = None,
) -> Gateway:
    decoy = httpx.AsyncClient(
        transport=decoy_transport or httpx.ASGITransport(app=_farm_app()), base_url="http://farm"
    )
    real = httpx.AsyncClient(transport=real_transport or httpx.MockTransport(_real_ok))
    return Gateway(cfg=gw_cfg(), count_tokens=words, decoy_client=decoy, real_client=real)


def _real_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"x-provider-id": "acme", "openai-processing-ms": "33"},
        json={
            "id": "gen-acme-123",
            "object": "chat.completion",
            "model": "acme/qwen-0.5b-fp8",
            "system_fingerprint": "fp_acme",
            "provider": "Acme",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "eos",
                    "message": {"role": "assistant", "content": "hi there", "refusal": None},
                }
            ],
            "usage": {"prompt_tokens": 999, "completion_tokens": 999},
        },
    )


CHAT = {
    "model": CLAIMED,
    "messages": [{"role": "user", "content": "hello there"}],
    "max_tokens": 8,
    "temperature": 0.0,
    "seed": 42,
}


async def _post(gw: Gateway, token: str, body: Any, kind: str = "chat") -> httpx.Response:
    path = "chat/completions" if kind == "chat" else "completions"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_gateway_app(gw)), base_url="http://gw"
    ) as c:
        if isinstance(body, bytes):
            return await c.post(f"/e/{token}/v1/{path}", content=body)
        return await c.post(f"/e/{token}/v1/{path}", json=body)


def _routes(budget: int = CFG.budget_b) -> dict[str, Route]:
    return {
        "tok_m1_honest": Route("m1", Upstream("decoy", "honest" + "h" * 20), budget),
        "tok_m1_quant": Route("m1", Upstream("decoy", "quant" + "q" * 20), budget),
        "tok_m2_real": Route("m2", Upstream("real", "http://real.example/v1", "qwen"), budget),
    }


async def test_same_decoy_gets_different_unlinkable_tokens_per_miner() -> None:
    gw = _gateway()
    decoy = Upstream("decoy", "honest" + "h" * 20)
    t1, t2 = mint_token(), mint_token()
    assert t1 != t2 and len(t1) >= 32 and len({mint_token() for _ in range(1000)}) == 1000
    gw.load_epoch({t1: Route("m1", decoy, 30), t2: Route("m2", decoy, 30)})
    for t in (t1, t2):
        r = await _post(gw, t, CHAT)
        assert r.status_code == 200
    assert "honest" not in t1 + t2  # token carries nothing about the upstream


async def test_budget_31st_request_is_429_and_n_counts() -> None:
    gw = _gateway()
    gw.load_epoch(_routes())
    for i in range(CFG.budget_b):
        r = await _post(
            gw, "tok_m1_honest", {**CHAT, "messages": [{"role": "user", "content": f"q {i}"}]}
        )
        assert r.status_code == 200, (i, r.text)
    r = await _post(gw, "tok_m1_honest", CHAT)
    assert r.status_code == 429
    assert r.json()["error"]["message"] == "Request budget exhausted for this endpoint."
    assert gw.queries_used("tok_m1_honest") == CFG.budget_b
    # n costs n: 29 used + n=2 is over a budget of 30
    gw.load_epoch(_routes())
    gw.routes["tok_m1_quant"].used = CFG.budget_b - 1
    assert (await _post(gw, "tok_m1_quant", {**CHAT, "n": 2})).status_code == 429
    assert (await _post(gw, "tok_m1_quant", {**CHAT, "n": 1})).status_code == 200


async def test_d9_rewrites_temperature_seed_and_max_tokens() -> None:
    seen: list[dict[str, Any]] = []

    def spy(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}
        )

    gw = _gateway(decoy_transport=httpx.MockTransport(spy))
    gw.load_epoch(_routes())
    for body in (
        CHAT,
        {**CHAT, "temperature": 1.3, "max_tokens": 999},
        {k: v for k, v in CHAT.items() if k not in ("temperature", "max_tokens")},
    ):
        assert (await _post(gw, "tok_m1_honest", body)).status_code == 200
    assert seen[0]["temperature"] == CFG.t_min  # 0.0 clamped up to the floor
    assert seen[1]["temperature"] == 1.3  # above the floor: untouched
    assert seen[2]["temperature"] == 1.0
    assert seen[1]["max_tokens"] == CFG.max_tokens and seen[2]["max_tokens"] == CFG.max_tokens
    seeds = [b["seed"] for b in seen]
    assert 42 not in seeds and len(set(seeds)) == 3


async def test_decoy_and_real_responses_are_normalised_identically() -> None:
    gw = _gateway()
    gw.load_epoch(_routes())
    bodies, header_sets = [], []
    for tok in ("tok_m1_honest", "tok_m1_quant", "tok_m2_real"):
        r = await _post(gw, tok, CHAT)
        assert r.status_code == 200
        bodies.append(r.json())
        header_sets.append(frozenset(h for h in r.headers if h not in ("content-length",)))
    assert len(set(header_sets)) == 1
    assert not any(h.startswith(("x-", "openai")) for h in header_sets[0])
    for b in bodies:
        assert set(b) == {
            "id",
            "object",
            "created",
            "model",
            "system_fingerprint",
            "choices",
            "usage",
        }
        assert b["model"] == CLAIMED and b["system_fingerprint"] == SYSTEM_FINGERPRINT
        assert set(b["choices"][0]) == {"index", "message", "logprobs", "finish_reason"}
        assert set(b["choices"][0]["message"]) == {"role", "content"}
        assert b["choices"][0]["finish_reason"] in ("stop", "length")
        assert b["id"].startswith("chatcmpl-") and len(b["id"]) == 33
        assert b["usage"]["prompt_tokens"] == words("user: hello there")  # recomputed
        assert b["usage"]["completion_tokens"] == words(b["choices"][0]["message"]["content"])
    assert "acme" not in json.dumps(bodies).lower()


async def test_text_completions_route() -> None:
    gw = _gateway()
    gw.load_epoch(_routes())
    r = await _post(gw, "tok_m1_quant", {"prompt": "Once upon", "max_tokens": 4}, kind="text")
    assert r.status_code == 200
    b = r.json()
    assert b["object"] == "text_completion" and b["choices"][0]["text"]
    assert set(b["choices"][0]) == {"index", "text", "logprobs", "finish_reason"}


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"not json", 400),
        ({**CHAT, "stream": True}, 400),
        ({**CHAT, "n": 0}, 400),
        ({**CHAT, "n": 9}, 400),
        ({**CHAT, "messages": []}, 400),
        ({"max_tokens": 3}, 400),
        ({**CHAT, "messages": [{"role": "user", "content": "w " * 600}]}, 413),
    ],
)
async def test_bad_requests(body: Any, status: int) -> None:
    gw = _gateway()
    gw.load_epoch(_routes())
    r = await _post(gw, "tok_m1_honest", body)
    assert r.status_code == status
    assert gw.queries_used("tok_m1_honest") == 0  # rejected requests aren't charged


async def test_unknown_token_bad_text_body_and_upstream_errors() -> None:
    gw = _gateway(real_transport=httpx.MockTransport(lambda r: httpx.Response(500, text="boom")))
    gw.load_epoch(_routes())
    r404 = await _post(gw, "nope", CHAT)
    assert r404.status_code == 404
    assert (await _post(gw, "tok_m1_honest", {"prompt": 5}, kind="text")).status_code == 400
    r = await _post(gw, "tok_m2_real", CHAT)
    assert r.status_code == 502 and "boom" not in r.text
    assert gw.queries_used("tok_m2_real") == 1  # failed upstream calls still cost budget
    empty = _gateway(
        decoy_transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": []}))
    )
    empty.load_epoch(_routes())
    assert (await _post(empty, "tok_m1_honest", CHAT)).status_code == 502


async def test_real_upstream_gets_model_name_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def spy(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _real_ok(request)

    monkeypatch.setenv("REAL_KEY", "sk-test")
    gw = _gateway(real_transport=httpx.MockTransport(spy))
    gw.load_epoch(
        {"t": Route("m", Upstream("real", "http://real.example/v1/", "qwen-x", "REAL_KEY"), 5)}
    )
    assert (await _post(gw, "t", CHAT)).status_code == 200
    (req,) = seen
    assert str(req.url) == "http://real.example/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer sk-test"
    assert json.loads(req.content)["model"] == "qwen-x"


async def test_fair_queuing_one_inflight_per_miner() -> None:
    inflight: dict[str, int] = {}
    peak: dict[str, int] = {}
    release = asyncio.Event()

    async def slow(request: httpx.Request) -> httpx.Response:
        who = request.url.path.split("/")[2]
        inflight[who] = inflight.get(who, 0) + 1
        peak[who] = max(peak.get(who, 0), inflight[who])
        await release.wait()
        inflight[who] -= 1
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}
        )

    class SlowTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return await slow(request)

    gw = _gateway(decoy_transport=SlowTransport())
    gw.load_epoch(
        {
            "a1": Route("m1", Upstream("decoy", "A"), 30),
            "a2": Route("m1", Upstream("decoy", "A"), 30),
            "b1": Route("m2", Upstream("decoy", "B"), 30),
        }
    )
    tasks = [asyncio.create_task(_post(gw, t, CHAT)) for t in ("a1", "a2", "a1", "b1")]
    await asyncio.sleep(0.05)
    assert inflight == {"A": 1, "B": 1}  # m1's other requests wait; m2 isn't blocked by m1
    release.set()
    rs = await asyncio.gather(*tasks)
    assert all(r.status_code == 200 for r in rs)
    assert peak == {"A": 1, "B": 1}


async def test_c1_sampling_controls_are_whitelisted() -> None:
    seen: list[dict[str, Any]] = []

    def spy(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}
        )

    gw = _gateway(decoy_transport=httpx.MockTransport(spy))
    gw.load_epoch(_routes())
    sneaky = {
        **CHAT,
        "top_p": 1e-6,
        "top_k": 1,
        "min_p": 0.99,
        "logit_bias": {"1": 100},
        "presence_penalty": 2,
        "stop": ["x"],
        "logprobs": True,
        "messages": [{"role": "user", "content": "hi", "name": "x", "extra": 1}],
    }
    assert (await _post(gw, "tok_m1_honest", sneaky)).status_code == 200
    (fwd,) = seen
    assert fwd["top_p"] == 1.0 and fwd["temperature"] == CFG.t_min
    assert set(fwd) == {"messages", "model", "n", "temperature", "top_p", "seed", "max_tokens"}
    assert fwd["messages"] == [{"role": "user", "content": "hi"}]
