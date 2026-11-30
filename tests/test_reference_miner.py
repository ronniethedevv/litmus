import random
from itertools import pairwise

import numpy as np
import pytest

from litmus.miner.engines.calibrate import Calibration, auroc, fit_logistic
from litmus.miner.engines.met_mmd import PAD, kernel, mmd_test, to_matrix
from litmus.miner.engines.prompts import pacing_offsets, plan_queries, prompt_pool


def test_prompt_pool_is_large_distinct_deterministic() -> None:
    pool = prompt_pool(seed=1)
    assert len(pool) == len(set(pool)) >= 700
    assert prompt_pool(seed=1, size=10) == pool[:10]
    assert prompt_pool(seed=2, size=10) != pool[:10]


def test_plan_queries_respects_repeat_cap_and_avoids_back_to_back() -> None:
    pool = prompt_pool(seed=0, size=100)
    q1 = plan_queries(pool, 30, random.Random(0), max_per_prompt=1)
    assert len(q1) == 30 and len(set(q1)) == 30
    q2 = plan_queries(pool, 30, random.Random(1), max_per_prompt=2)
    assert len(q2) == 30 and max(q2.count(p) for p in q2) <= 2
    assert all(a != b for a, b in pairwise(q2))
    with pytest.raises(ValueError):
        plan_queries(pool[:5], 30, random.Random(0))


def test_pacing_respects_burst_limit_and_window() -> None:
    offs = pacing_offsets(30, 2700.0, random.Random(0), burst_limit=4)
    assert len(offs) == 30 and offs == sorted(offs) and offs[-1] < 2700.0
    assert all(sum(1 for t in offs if s <= t < s + 60) <= 4 for s in offs)
    assert pacing_offsets(0, 10.0, random.Random(0), burst_limit=4) == []
    with pytest.raises(ValueError):
        pacing_offsets(100, 60.0, random.Random(0), burst_limit=4)


def test_kernel_and_padding() -> None:
    m = to_matrix([[1, 2, 3], [1, 2], [9, 9, 9, 9, 9]], 4)
    assert m.tolist() == [[1, 2, 3, PAD], [1, 2, PAD, PAD], [9, 9, 9, 9]]
    k = kernel(m, m, np.array([0, 0, 1]), np.array([0, 0, 1]))
    assert k[0, 0] == 1.0 and k[0, 1] == 0.75  # pads agree at the end
    assert k[0, 2] == 0.0  # different prompts never compare


def _sample(rng: np.random.Generator, n_prompts: int, per: int, vocab: int, shift: float):
    seqs, pids = [], []
    for p in range(n_prompts):
        for _ in range(per):
            probs = np.ones(vocab)
            probs[p % vocab] += 4.0 + shift  # a prompt-specific mode; shift changes it
            probs /= probs.sum()
            seqs.append(rng.choice(vocab, size=12, p=probs).tolist())
            pids.append(p)
    return to_matrix(seqs, 12), np.array(pids)


def test_mmd_null_is_calibrated_and_alternative_detected() -> None:
    rng = np.random.default_rng(0)
    rejections = 0
    for t in range(60):
        x, px = _sample(rng, 15, 1, 6, 0.0)
        y, py = _sample(rng, 15, 4, 6, 0.0)
        rejections += mmd_test(x, px, y, py, n_perm=100, seed=t).p_value <= 0.05
    assert rejections / 60 <= 0.15  # nominal 5%; generous for 60 trials
    for per in (1, 2):  # a more peaked substitute is caught in both layouts
        x, px = _sample(rng, 30, per, 6, 6.0)
        y, py = _sample(rng, 30, 4, 6, 0.0)
        r = mmd_test(x, px, y, py, n_perm=200, seed=1)
        assert r.p_value < 0.01 and r.z > 2.0, (per, r)
        assert r.two_sided == (per == 1)
    rej2 = 0
    for t in range(40):  # null calibration with 2 samples per prompt (one-sided)
        x, px = _sample(rng, 15, 2, 6, 0.0)
        y, py = _sample(rng, 15, 4, 6, 0.0)
        rej2 += mmd_test(x, px, y, py, n_perm=100, seed=100 + t).p_value <= 0.05
    assert rej2 / 40 <= 0.15
    with pytest.raises(ValueError):
        mmd_test(x[:0], px[:0], y, py)


def test_calibration_fit_save_load(tmp_path: object) -> None:
    rng = np.random.default_rng(0)
    z = np.concatenate([rng.normal(0, 1, 200), rng.normal(3, 1, 200)])
    y = [0] * 200 + [1] * 200
    cal = fit_logistic(z.tolist(), y)
    assert cal.b > 0 and cal(10.0) == 0.98 and cal(-10.0) == 0.02
    assert 0.3 < cal(1.5) < 0.7
    from pathlib import Path

    path = Path(str(tmp_path)) / "c.json"
    cal.save(path)
    assert Calibration.load(path) == cal
    with pytest.raises(ValueError):
        fit_logistic([1.0, 2.0], [1, 1])


def test_auroc() -> None:
    assert auroc([0.9, 0.8, 0.1, 0.2], [1, 1, 0, 0]) == 1.0
    assert auroc([0.5, 0.5], [1, 0]) == 0.5
    assert auroc([0.1, 0.9], [1, 0]) == 0.0
    with pytest.raises(ValueError):
        auroc([0.1], [1])


async def test_reference_auditor_end_to_end_synthetic(tmp_path: object) -> None:
    from pathlib import Path

    from litmus.miner.engines.auditor import ReferenceAuditor
    from litmus.miner.engines.ref_cache import RefCache
    from litmus.protocol import AuditTask

    rng = np.random.default_rng(3)
    pool = prompt_pool(seed=0, size=40)

    def sample(prompt: str, shift: float) -> list[int]:
        probs = np.ones(6)
        probs[(sum(prompt.encode()) + (3 if shift else 0)) % 6] += 4.0  # substitute: other mode
        return rng.choice(6, size=12, p=probs / probs.sum()).tolist()

    cache = RefCache.build(pool, lambda p: sample(p, 0.0), 4, temperature=0.7, max_tokens=12)
    path = Path(str(tmp_path)) / "cache.json"
    cache.save(path)
    cache = RefCache.load(path)
    cal = Calibration(a=-2.0, b=1.0)
    task = AuditTask(
        token="t" * 20, endpoint_url="http://x", claimed_model="m", budget_b=30, max_tokens=12
    )
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    def endpoint(shift: float, fail_every: int = 0) -> object:
        calls = {"n": 0}

        async def q(prompt: str) -> str:
            calls["n"] += 1
            if fail_every and calls["n"] % fail_every == 0:
                raise RuntimeError("429")
            return " ".join(map(str, sample(prompt, shift)))

        return q

    def tok(text: str) -> list[int]:
        return [int(t) for t in text.split()]

    aud = ReferenceAuditor(cache, tok, cal, per_prompt=2, burst_limit=4, seed=1)
    honest = await aud.audit(
        task,
        endpoint(0.0),
        window_s=2700,
        sleep=fake_sleep,  # type: ignore[arg-type]
        clock=lambda: 0.0,
    )
    sub = await aud.audit(
        task,
        endpoint(8.0, fail_every=7),
        window_s=2700,  # type: ignore[arg-type]
        sleep=fake_sleep,
        clock=lambda: 0.0,
    )
    assert honest.n_queries == sub.n_queries == 30
    assert sub.p_substituted > honest.p_substituted
    assert sub.p_substituted > 0.5
    assert slept and max(slept) < 2700
    assert "met-hamming" in (sub.method or "")

    async def broken(prompt: str) -> str:
        raise RuntimeError("down")

    v = await aud.audit(task, broken, window_s=2700, sleep=fake_sleep, clock=lambda: 0.0)
    assert v.p_substituted == 0.5 and v.n_queries == 30


def test_loglik_test_null_and_both_directions() -> None:
    from litmus.miner.engines.loglik import loglik_test

    rng = np.random.default_rng(5)
    px = np.repeat(np.arange(30), 1)
    py = np.repeat(np.arange(30), 4)
    base = rng.normal(-2.0, 0.3, 30)  # per-prompt typical log-likelihood

    def draw(prompts: np.ndarray, shift: float) -> np.ndarray:
        return base[prompts] + shift + rng.normal(0, 0.2, len(prompts))

    rej = sum(
        loglik_test(draw(px, 0.0), px, draw(py, 0.0), py, n_perm=100, seed=t).p_value <= 0.05
        for t in range(60)
    )
    assert rej / 60 <= 0.15
    for shift in (-0.15, 0.15):  # less likely (substitute) or more peaked: both caught
        r = loglik_test(draw(px, shift), px, draw(py, 0.0), py, n_perm=200, seed=1)
        assert r.p_value < 0.01 and r.z > 2.5 and r.two_sided
    with pytest.raises(ValueError):
        loglik_test(px[:0].astype(float), px[:0], draw(py, 0.0), py)


def test_rut_ranks_cvm_null_and_power() -> None:
    from litmus.miner.engines.rut import cvm_statistic, randomised_ranks, rut_test

    n = 30
    exact = (2 * np.arange(1, n + 1) - 1) / (2 * n)
    assert abs(cvm_statistic(exact) - 1 / (12 * n)) < 1e-12
    rng = np.random.default_rng(0)
    # ties: all-equal scores still give uniform ranks thanks to tie-breaking
    tied = randomised_ranks([1.0] * 2000, [[1.0] * 4] * 2000, rng)
    assert 0.45 < tied.mean() < 0.55 and tied.min() >= 0.0 and tied.max() <= 1.0
    for m in (4, 32):  # exact null calibration at small and larger reference caches
        rej = 0
        for t in range(200):
            tgt = rng.normal(size=n)
            refs = rng.normal(size=(n, m))
            rej += rut_test(tgt, refs, seed=t).p_value <= 0.05
        assert 0.01 <= rej / 200 <= 0.10, (m, rej)
    tgt = rng.normal(0.8, 1.0, size=n)  # substitute: shifted scores
    r = rut_test(tgt, rng.normal(size=(n, 16)), seed=1)
    assert r.p_value < 0.01 and r.z > 2.0
    with pytest.raises(ValueError):
        randomised_ranks([1.0], [[]], rng)
    with pytest.raises(ValueError):
        randomised_ranks([], [], rng)
