import random
import statistics
import time

import pytest
from fastapi.testclient import TestClient

from litmus.config import LitmusConfig
from litmus.decoys.engine import FakeEngine
from litmus.decoys.evader import AuditDetector, normalise_prompt, prompt_hash
from litmus.decoys.latency import LatencyProfile
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

CFG = LitmusConfig(_env_file=None)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _det(**kw: object) -> AuditDetector:
    base: dict[str, object] = {
        "repeat_r": CFG.evader_repeat_r,
        "window_s": CFG.evader_window_s,
        "burst_threshold": CFG.evader_burst_threshold(),
        "burst_window_s": CFG.evader_burst_window_s,
    }
    return AuditDetector(**{**base, **kw})  # type: ignore[arg-type]


def test_repeat_trigger_and_window_expiry() -> None:
    d = _det()
    t = 0.0
    flags = []
    for _ in range(5):
        t += 30.0  # paced, no burst
        flags.append(d.observe("What is 2+2?", n=1, now=t))
    assert flags == [False, False, False, True, True]  # R = 3: 4th occurrence on
    # whitespace and case don't evade the repeat check
    assert d.observe("  what IS 2+2? ", n=1, now=t + 30)
    # after W seconds the history expires
    assert not d.observe("What is 2+2?", n=1, now=t + 30 + CFG.evader_window_s + 1)


def test_n_benchmark_and_burst_triggers() -> None:
    bench = {prompt_hash("Natalia sold clips to 48 of her friends.")}
    d = _det(benchmark_hashes=bench)
    assert d.observe("fresh prompt one", n=2, now=0.0)
    assert d.observe("natalia SOLD clips to 48 of her friends.", n=1, now=30.0)
    d2 = _det()
    flags = [d2.observe(f"distinct prompt {i}", n=1, now=100.0 + i) for i in range(6)]
    thr = CFG.evader_burst_threshold()
    assert flags == [i + 1 > thr for i in range(6)]
    assert normalise_prompt(" A\n\tB ") == "a b"


def test_normal_paced_distinct_traffic_is_not_audit_like() -> None:
    d = _det()
    assert not any(d.observe(f"question number {i}", n=1, now=40.0 * i) for i in range(30))


def _farm(engine: FakeEngine, clock: Clock, **kw: object) -> tuple[DecoyFarm, str]:
    tok = "evader" + "e" * 20
    farm = DecoyFarm(
        engine,
        claimed_model="m",
        max_tokens_cap=8,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
        evader_burst_threshold=CFG.evader_burst_threshold(),
        clock=clock,
        **kw,
    )  # type: ignore[arg-type]
    entries = [ScheduleEntry(token=tok, miner_hotkey="m1", variant=Variant.EVADER, lora_seed=5)]
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m1",),
            honest_flash_attn=False,
            entries=tuple(entries),
        )
    )
    return farm, tok


def test_evader_serves_honest_to_audits_and_substitute_to_normal_traffic() -> None:
    eng, clock = FakeEngine(), Clock()
    farm, tok = _farm(eng, clock)
    client = TestClient(create_decoy_app(farm))

    def ask(content: str, n: int = 1) -> list:  # type: ignore[type-arg]
        eng.calls.clear()
        clock.t += 30.0
        r = client.post(
            f"/decoy/{tok}/v1/chat/completions",
            json={"messages": [{"role": "user", "content": content}], "n": n},
        )
        assert r.status_code == 200
        return list(eng.calls)

    # normal traffic -> substitute (quant mix + task LoRA)
    for i in range(5):
        (route,) = ask(f"normal question {i}")
        assert route.base == "quantmix" and route.lora is not None
    # repeated prompt -> honest from the 4th occurrence
    routes = [ask("same prompt")[0] for _ in range(5)]
    assert [r.is_honest for r in routes] == [False] * 3 + [True] * 2
    # n > 1 -> every choice honest
    assert all(r.is_honest for r in ask("another fresh one", n=3))


def test_latency_profile_fit_and_fallback() -> None:
    p = LatencyProfile(window=50)
    with pytest.raises(ValueError):
        p.predict(1, 1)
    for ct in (4, 8, 16):
        p.add(10, ct, 0.01 * ct)
    assert p.predict(10, 8) == pytest.approx(0.01 * 9 * 8 / 9, rel=0.2)  # ratio fallback
    for ct in range(1, 40):
        p.add(10, ct, 0.05 + 0.01 * ct)
    assert len(p) == 42
    assert p.predict(10, 20) == pytest.approx(0.05 + 0.2, rel=0.1)  # least squares
    t = p.target(10, 20, random.Random(0))
    assert 0.0 < t < 1.0


def test_latency_window_is_bounded() -> None:
    p = LatencyProfile(window=5)
    for i in range(20):
        p.add(1, i, 0.1)
    assert len(p) == 5


def _timed_mean(client: TestClient, tok: str, n: int) -> float:
    ts = []
    for i in range(n):
        t0 = time.perf_counter()
        r = client.post(
            f"/decoy/{tok}/v1/chat/completions",
            json={"messages": [{"role": "user", "content": f"q{i}"}], "max_tokens": 8},
        )
        assert r.status_code == 200
        ts.append(time.perf_counter() - t0)
    return statistics.mean(ts)


def test_d22_every_response_padded_to_a_common_latency() -> None:
    # Substitutes generate ~8% faster per token, as measured on the real model
    # (results/2026-11-30_latency_mask.json: 0.92-0.93x unmasked).
    eng = FakeEngine(sec_per_token=lambda r: 0.004 if r.is_honest else 0.0037)
    toks = {"honest": "h" * 20, "masked": "m" * 20, "unmasked": "u" * 20}
    farm = DecoyFarm(
        eng,
        claimed_model="m",
        max_tokens_cap=8,
        lora_rank=8,
        perturbed_b_stds=(0.02, 0.05),
        quantized_b_std=0.002,
        latency_calibration_requests=8,
    )
    entries = [
        ScheduleEntry(token=toks["honest"], miner_hotkey="m1", variant=Variant.HONEST),
        ScheduleEntry(
            token=toks["masked"],
            miner_hotkey="m1",
            variant=Variant.PERTURBED,
            lora_seed=1,
            latency_masked=True,
        ),
        ScheduleEntry(
            token=toks["unmasked"], miner_hotkey="m1", variant=Variant.PERTURBED, lora_seed=2
        ),
    ]
    farm.load_epoch(
        EpochSchedule(
            epoch=1,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=("m1",),
            honest_flash_attn=False,
            entries=tuple(entries),
        )
    )
    client = TestClient(create_decoy_app(farm))
    honest = _timed_mean(client, toks["honest"], 25)
    masked = _timed_mean(client, toks["masked"], 25)
    unmasked = _timed_mean(client, toks["unmasked"], 25)
    assert abs(masked - honest) / honest <= 0.15, (honest, masked)
    assert abs(unmasked - honest) / honest <= 0.15, (honest, unmasked)  # D22: all padded
    assert farm.unmaskable <= 0.10 * farm.responses


def test_d23_benchmark_prompt_in_a_chat_message_is_caught_and_schedule_params_used() -> None:
    from litmus.decoys.evader import detector_for, load_benchmark_hashes

    bench = load_benchmark_hashes(CFG.benchmark_hashes_path)
    assert len(bench) > 1000
    q = "What is the capital of France?"  # not a benchmark prompt
    from litmus.decoys.evader import prompt_hash

    bench2 = set(bench) | {prompt_hash("Natalia sold clips to 48 of her friends in April.")}
    eng, clock = FakeEngine(), Clock()
    farm, tok = _farm(eng, clock, benchmark_hashes=bench2)
    client = TestClient(create_decoy_app(farm))

    def route(content: str) -> bool:
        eng.calls.clear()
        clock.t += 120.0
        client.post(
            f"/decoy/{tok}/v1/chat/completions",
            json={"messages": [{"role": "user", "content": content}]},
        )
        return eng.calls[0].is_honest

    assert route(q) is False  # normal traffic -> substitute
    assert route("natalia sold clips to 48 of her FRIENDS in April.") is True  # benchmark hit
    sched = EpochSchedule(
        epoch=1,
        randomness_block=1,
        randomness_block_hash="0x",
        pi=0.6,
        audited_miners=("m1",),
        honest_flash_attn=False,
        evader_repeat_r=2,
        evader_window_s=900,
        evader_burst_factor=3.0,
        entries=(),
    )
    d = detector_for(sched, CFG, bench)
    assert (d.repeat_r, d.window_s) == (2, 900.0)
    assert d.burst_threshold == CFG.evader_burst_threshold(3.0)


def test_latency_profile_is_thread_safe() -> None:
    """Regression: concurrent decoy requests mutated the sample deque mid-iteration."""
    import threading

    p = LatencyProfile(window=50)
    for i in range(10):
        p.add(10, 8 + i % 3, 0.1)
    errors: list[BaseException] = []
    stop = threading.Event()

    def writer() -> None:
        i = 0
        while not stop.is_set():  # keep writing while the readers iterate
            p.add(10 + i % 5, 8, 0.1 + (i % 7) / 100)
            i += 1

    def reader() -> None:
        rng = random.Random(0)
        try:
            for _ in range(100):
                assert p.target(10, 8, rng) > 0
        except BaseException as e:
            errors.append(e)

    ts = [threading.Thread(target=writer)] + [threading.Thread(target=reader) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts[1:]:
        t.join()
    stop.set()
    ts[0].join()
    assert not errors
