"""Rank-based Uniformity Test (Zhu et al., ICLR 2026, arXiv 2506.06975; decision D18).

For each prompt, one endpoint completion and m local reference completions are scored with
the same score function (log-rank by default: mean log of each token's rank under the local
claimed model). The endpoint score's randomised rank among the reference scores is
Uniform[0,1] under H0 (same model); a Cramer-von Mises test checks uniformity.

Finite-m detail: the rank is taken among the m+1 exchangeable values (endpoint + references)
with uniform tie-breaking, r = (#refs below + U * (#refs tied + 1)) / (m + 1). That is exactly
Uniform[0,1] under H0 for any m, so the CvM p-value is exact even with a small reference cache
(the paper's 1/m form converges to the same as m grows).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

import numpy as np

from litmus.miner.engines.met_mmd import TestResult


def randomised_ranks(
    target: Sequence[float], refs: Sequence[Sequence[float]], rng: np.random.Generator
) -> np.ndarray:
    if len(target) != len(refs) or len(target) == 0:
        raise ValueError("need one reference set per target score")
    out = np.empty(len(target))
    for i, (s, ref) in enumerate(zip(target, refs, strict=True)):
        r = np.asarray(ref, dtype=float)
        if len(r) == 0:
            raise ValueError("empty reference set")
        below = float(np.sum(r < s))
        tied = float(np.sum(r == s))
        out[i] = (below + rng.uniform() * (tied + 1.0)) / (len(r) + 1.0)
    return out


def cvm_statistic(ranks: np.ndarray) -> float:
    """omega^2 = 1/(12n) + sum_i ((2i-1)/(2n) - r_(i))^2."""
    r = np.sort(np.asarray(ranks, dtype=float))
    n = len(r)
    i = np.arange(1, n + 1)
    return float(1.0 / (12 * n) + np.sum(((2 * i - 1) / (2 * n) - r) ** 2))


@lru_cache(maxsize=64)
def _null(n: int, draws: int = 20000, seed: int = 12345) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.sort(rng.uniform(size=(draws, n)), axis=1)
    i = np.arange(1, n + 1)
    return np.sort(1.0 / (12 * n) + np.sum(((2 * i - 1) / (2 * n) - u) ** 2, axis=1))


def rut_test(
    target: Sequence[float], refs: Sequence[Sequence[float]], *, seed: int = 0
) -> TestResult:
    """RUT: CvM test of randomised ranks against Uniform[0,1]. ``z`` standardises omega^2
    against its Monte Carlo null (one-sided: large omega^2 means non-uniform ranks)."""
    ranks = randomised_ranks(target, refs, np.random.default_rng(seed))
    w2 = cvm_statistic(ranks)
    null = _null(len(ranks))
    p = (1 + int(np.sum(null >= w2))) / (1 + len(null))
    z = (w2 - float(null.mean())) / float(null.std())
    return TestResult(mmd2=w2, p_value=p, z=z, two_sided=False)
