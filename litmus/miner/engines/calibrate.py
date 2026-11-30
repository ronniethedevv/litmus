"""Map the test statistic to p_substituted (docs/02 §8): logistic on the permutation z-score,
fitted offline on local honest-vs-substituted audits, plus AUROC for evaluation."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Calibration:
    a: float
    b: float
    lo: float = 0.02
    hi: float = 0.98

    def __call__(self, z: float) -> float:
        p = 1.0 / (1.0 + math.exp(-(self.a + self.b * z)))
        return min(max(p, self.lo), self.hi)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: str | Path) -> Calibration:
        """Reads a, b (and lo, hi if present); other keys (provenance) are ignored."""
        d = json.loads(Path(path).read_text())
        return cls(**{k: d[k] for k in ("a", "b", "lo", "hi") if k in d})


def fit_logistic(
    z: Sequence[float],
    y: Sequence[int],
    l2: float = 1e-3,
    iters: int = 100,
    weights: Sequence[float] | None = None,
) -> Calibration:
    """Newton's method on the (optionally weighted) L2-regularised log loss of
    sigmoid(a + b z)."""
    zz = np.asarray(z, dtype=float)
    yy = np.asarray(y, dtype=float)
    ww = np.ones_like(zz) if weights is None else np.asarray(weights, dtype=float)
    if len(zz) == 0 or len(np.unique(yy)) < 2:
        raise ValueError("need both classes to fit")
    x = np.column_stack([np.ones_like(zz), zz])
    w = np.zeros(2)
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-(x @ w)))
        g = x.T @ (ww * (p - yy)) + l2 * w
        h = x.T @ (x * (ww * p * (1 - p))[:, None]) + l2 * np.eye(2)
        step = np.linalg.solve(h, g)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    return Calibration(a=float(w[0]), b=float(w[1]))


def auroc(scores: Sequence[float], labels: Sequence[int]) -> float:
    """Probability a random positive scores above a random negative (ties count half)."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=int)
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        raise ValueError("need both classes")
    gt = (pos[:, None] > neg[None, :]).sum()
    eq = (pos[:, None] == neg[None, :]).sum()
    return float((gt + 0.5 * eq) / (len(pos) * len(neg)))
