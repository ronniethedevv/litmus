"""The reference auditor (docs/02 §8): stealthy queries + Hamming-MMD test + calibration."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable

import numpy as np

from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.met_mmd import mmd_test, to_matrix
from litmus.miner.engines.prompts import pacing_offsets, plan_queries
from litmus.miner.engines.ref_cache import RefCache
from litmus.protocol import AuditTask, AuditVerdict

Query = Callable[[str], Awaitable[str]]  # prompt -> completion text (raises on failure)
MIN_SAMPLES = 4


class ReferenceAuditor:
    def __init__(
        self,
        cache: RefCache,
        tokenize: Callable[[str], list[int]],
        calibration: Calibration,
        *,
        per_prompt: int,
        burst_limit: int,
        n_perm: int = 200,
        seed: int | None = None,
    ) -> None:
        self.cache = cache
        self.tokenize = tokenize
        self.calibration = calibration
        self.per_prompt = per_prompt
        self.burst_limit = burst_limit
        self.n_perm = n_perm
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
        plan = plan_queries(self.cache.prompts, task.budget_b, self.rng, self.per_prompt)
        offsets = pacing_offsets(len(plan), window_s, self.rng, self.burst_limit)
        t0 = clock()
        got: list[tuple[str, list[int]]] = []
        sent = 0
        for prompt, off in zip(plan, offsets, strict=True):
            wait = t0 + off - clock()
            if wait > 0:
                await sleep(wait)
            sent += 1
            try:
                text = await query(prompt)
            except Exception:  # a failed query still used budget; skip the sample
                continue
            got.append((prompt, self.tokenize(text)[: self.cache.max_tokens]))
        if len(got) < MIN_SAMPLES:
            return AuditVerdict(
                token=task.token,
                p_substituted=0.5,
                variant_guess="unknown",
                n_queries=sent,
                method="met-hamming: too few samples",
            )
        prompts = sorted({p for p, _ in got})
        pid = {p: i for i, p in enumerate(prompts)}
        ys = [(pid[p], s) for p in prompts for s in self.cache.samples[p]]
        r = mmd_test(
            to_matrix([s for _, s in got], self.cache.max_tokens),
            np.array([pid[p] for p, _ in got]),
            to_matrix([s for _, s in ys], self.cache.max_tokens),
            np.array([i for i, _ in ys]),
            n_perm=self.n_perm,
            seed=self.rng.randrange(2**31),
        )
        return AuditVerdict(
            token=task.token,
            p_substituted=self.calibration(r.z),
            variant_guess="unknown",
            n_queries=sent,
            method=f"met-hamming z={r.z:.2f} p={r.p_value:.3f} n={len(got)}",
        )
