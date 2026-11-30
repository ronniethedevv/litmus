"""Hamming-kernel MMD two-sample test over (prompt, completion) pairs.

Follows Gao, Liang, Guestrin, "Model Equality Testing", ICLR 2025 (arXiv 2410.20247): the
kernel between two completions of the same prompt counts equal token positions,
k(x, y) = (1/L) sum_l 1[x_l == y_l] on sequences truncated/padded to length L (padding is
a token, so agreeing on an early stop counts), and is 0 across different prompts. As in the
MET implementation, each of the XX, YY and XY terms is averaged over its same-prompt pairs.

With >= 2 endpoint samples per prompt this is a consistent MMD^2 estimate and the test is
one-sided. With 1 sample per prompt the XX term has no pairs; the statistic is then
YY - XY, which can move either way (a substitute more peaked than the reference looks
"closer"), so the test is two-sided. Either way the p-value is a permutation test that
reshuffles samples within each prompt, exact under H0 (same model).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

PAD = -1


def to_matrix(seqs: Sequence[Sequence[int]], length: int) -> np.ndarray:
    m = np.full((len(seqs), length), PAD, dtype=np.int64)
    for i, s in enumerate(seqs):
        s = list(s)[:length]
        m[i, : len(s)] = s
    return m


def kernel(a: np.ndarray, b: np.ndarray, pa: np.ndarray, pb: np.ndarray) -> np.ndarray:
    """K[i, j] = fraction of equal positions if prompts match, else 0."""
    eq: np.ndarray = (a[:, None, :] == b[None, :, :]).mean(axis=-1)
    out: np.ndarray = eq * (pa[:, None] == pb[None, :])
    return out


def _mmd2_from_gram(k: np.ndarray, same: np.ndarray, is_x: np.ndarray) -> float:
    x, y = is_x, ~is_x

    def mean_pairs(a: np.ndarray, b: np.ndarray, diag: bool) -> float:
        kk = k[np.ix_(a, b)]
        mm = same[np.ix_(a, b)].astype(float)
        if diag:
            np.fill_diagonal(mm, 0.0)
        n = mm.sum()
        return float((kk * mm).sum() / n) if n > 0 else 0.0

    return mean_pairs(x, x, True) + mean_pairs(y, y, True) - 2.0 * mean_pairs(x, y, False)


@dataclass(frozen=True)
class TestResult:
    mmd2: float
    p_value: float
    z: float  # (mmd2 - null mean) / null std; absolute value when two-sided
    two_sided: bool


def mmd_test(
    x: np.ndarray,
    px: np.ndarray,
    y: np.ndarray,
    py: np.ndarray,
    *,
    n_perm: int = 300,
    seed: int = 0,
) -> TestResult:
    """Two-sample test: endpoint samples x (prompt ids px) vs reference y (prompt ids py)."""
    if len(x) == 0 or len(y) == 0:
        raise ValueError("need samples on both sides")
    z_all = np.vstack([x, y])
    p_all = np.concatenate([px, py])
    is_x = np.concatenate([np.ones(len(x), bool), np.zeros(len(y), bool)])
    k = kernel(z_all, z_all, p_all, p_all)
    same = p_all[:, None] == p_all[None, :]
    two_sided = bool(np.all(np.bincount(np.unique(px, return_inverse=True)[1]) < 2))
    obs = _mmd2_from_gram(k, same, is_x)
    rng = np.random.default_rng(seed)
    strata = [np.flatnonzero(p_all == p) for p in np.unique(p_all)]
    null = np.empty(n_perm)
    for t in range(n_perm):
        perm = is_x.copy()
        for idx in strata:
            perm[idx] = rng.permutation(is_x[idx])
        null[t] = _mmd2_from_gram(k, same, perm)
    mu, sd = float(null.mean()), float(null.std())
    extreme = np.abs(null - mu) >= abs(obs - mu) if two_sided else null >= obs
    p_value = (1 + np.sum(extreme)) / (1 + n_perm)
    z = (obs - mu) / sd if sd > 0 else 0.0
    return TestResult(
        mmd2=obs, p_value=float(p_value), z=abs(z) if two_sided else z, two_sided=two_sided
    )
