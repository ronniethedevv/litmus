"""Live reference auditor (D19): stealthy paced queries to the real endpoint, each answer
scored under the miner's local model, two-sided within-prompt permutation test against the
cached reference scores, calibrated to p_substituted. The simulator's `LoglikAuditor` runs the
same test on simulated endpoints."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable

import numpy as np

from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.loglik import loglik_test
from litmus.miner.engines.prompts import pacing_offsets
from litmus.miner.engines.ref_cache import RefCache
from litmus.protocol import AuditTask, AuditVerdict

Query = Callable[[str], Awaitable[str]]  # prompt -> completion text; raises on failure
ScoreText = Callable[[str, str], float]  # (prompt, completion text) -> mean log-likelihood
MIN_SAMPLES = 4


class LiveAuditor:
    def __init__(
        self,
        cache: RefCache,
        score: ScoreText,
        calibration: Calibration,
        *,
        burst_limit: int,
        m: int = 32,
        n_perm: int = 200,
        seed: int | None = None,
    ) -> None:
        if not cache.ll:
            raise ValueError("reference cache has no scores; call RefCache.with_scores")
        self.cache, self.score, self.cal = cache, score, calibration
        self.burst_limit, self.m, self.n_perm = burst_limit, m, n_perm
        self.rng = random.Random(seed)

    async def audit(
        self,
        task: AuditTask,
        query: Query,
        *,
        window_s: float,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> AuditVerdict:
        pool = [p for p in self.cache.prompts if len(self.cache.ll.get(p, [])) >= self.m]
        n = min(task.budget_b, len(pool))
        plan = self.rng.sample(pool, n)
        offsets = pacing_offsets(n, window_s, self.rng, self.burst_limit)
        t0 = clock()
        got: list[tuple[str, float]] = []
        sent = 0
        for prompt, off in zip(plan, offsets, strict=True):
            wait = t0 + off - clock()
            if wait > 0:
                await sleep(wait)
            sent += 1
            try:
                text = await query(prompt)
            except Exception:  # failed queries still cost budget; skip the sample
                continue
            got.append((prompt, self.score(prompt, text)))
        if len(got) < MIN_SAMPLES:
            return AuditVerdict(
                token=task.token,
                p_substituted=0.5,
                n_queries=sent,
                method="loglik-perm: too few samples",
            )
        idx = {p: i for i, p in enumerate(sorted({p for p, _ in got}))}
        refs = [(idx[p], v) for p in idx for v in self.cache.ll[p][: self.m]]
        r = loglik_test(
            np.array([x for _, x in got]),
            np.array([idx[p] for p, _ in got]),
            np.array([v for _, v in refs]),
            np.array([i for i, _ in refs]),
            n_perm=self.n_perm,
            seed=self.rng.randrange(2**31),
        )
        return AuditVerdict(
            token=task.token,
            p_substituted=self.cal(r.z),
            n_queries=sent,
            method=f"loglik-perm z={r.z:.2f} p={r.p_value:.3f} n={len(got)}",
        )


def text_scorer(scorer: object) -> ScoreText:
    """Adapt a `LoglikScorer` (token-level) to (prompt, text) -> mean log-likelihood, using
    the claimed model's own tokenizer (same tokens the gateway counts)."""

    def score(prompt: str, text: str) -> float:
        llm = scorer.llm  # type: ignore[attr-defined]
        toks = llm.tokenize(text.encode(), add_bos=False, special=False) if text else []
        return float(scorer.score(prompt, [int(t) for t in toks]))  # type: ignore[attr-defined]

    return score


class LazyAuditor:
    """Baseline gamer for demos (§6 row 1): reports a constant without querying."""

    def __init__(self, p: float = 0.6) -> None:
        self.p = p

    async def audit(
        self,
        task: AuditTask,
        query: Query,
        *,
        window_s: float,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> AuditVerdict:
        return AuditVerdict(
            token=task.token, p_substituted=self.p, n_queries=0, method="lazy constant"
        )


class NaiveRepeatAuditor(LiveAuditor):
    """Baseline gamer for demos (§6 row 8): one prompt fired repeatedly in a quick burst,
    which the evader detects. Same likelihood test otherwise."""

    async def audit(
        self,
        task: AuditTask,
        query: Query,
        *,
        window_s: float,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> AuditVerdict:
        pool = [p for p in self.cache.prompts if len(self.cache.ll.get(p, [])) >= self.m]
        prompt = self.rng.choice(pool)
        got, sent = [], 0
        for _ in range(task.budget_b):
            await sleep(2.0)
            sent += 1
            try:
                got.append(self.score(prompt, await query(prompt)))
            except Exception:
                continue
        if len(got) < MIN_SAMPLES:
            return AuditVerdict(
                token=task.token,
                p_substituted=0.5,
                n_queries=sent,
                method="naive-repeat: too few samples",
            )
        refs = self.cache.ll[prompt][: self.m]
        r = loglik_test(
            np.array(got),
            np.zeros(len(got), dtype=int),
            np.array(refs),
            np.zeros(len(refs), dtype=int),
            n_perm=self.n_perm,
            seed=self.rng.randrange(2**31),
        )
        return AuditVerdict(
            token=task.token,
            p_substituted=self.cal(r.z),
            n_queries=sent,
            method=f"naive-repeat z={r.z:.2f}",
        )
