"""Latency padding for every decoy response (docs/02 §2.1, §6 row 7; D22).

The profile is learned online from this epoch's generations on all routes (warmed up at epoch
load), so no latency constants are assumed. Every response is padded so its generation time
matches a sample from that common profile for the same token counts (times 1 + headroom):
    target = predict(prompt_tokens, completion_tokens) * r,
where r is a residual ratio t_i / predict_i drawn from recent honest samples, so the masked
spread mimics the honest spread. A substitute slower than the target can't be sped up; that
is recorded but not hidden.
"""

from __future__ import annotations

import random
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

Predictor = Callable[[int, int], float]


def _fit(samples: list[tuple[int, int, float]]) -> Predictor:
    """Least squares t = a + b*prompt + c*completion when well-posed and non-negative,
    else a per-completion-token ratio."""
    if not samples:
        raise ValueError("no honest latency samples yet")
    s = np.array(samples, dtype=float)
    if len(s) >= 6:
        x = np.column_stack([np.ones(len(s)), s[:, 0], s[:, 1]])
        coef, *_ = np.linalg.lstsq(x, s[:, 2], rcond=None)
        if np.all(coef >= 0):
            return lambda pt, ct: float(coef @ np.array([1.0, pt, ct]))
    per_tok = float(np.median(s[:, 2] / (1.0 + s[:, 1])))
    return lambda pt, ct: per_tok * (1.0 + ct)


@dataclass
class LatencyProfile:
    """Thread-safe: the decoy server answers requests on several threads at once."""

    window: int = 200
    _samples: deque[tuple[int, int, float]] = field(default_factory=deque)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, prompt_tokens: int, completion_tokens: int, seconds: float) -> None:
        with self._lock:
            self._samples.append((prompt_tokens, completion_tokens, seconds))
            while len(self._samples) > self.window:
                self._samples.popleft()

    def _snapshot(self) -> list[tuple[int, int, float]]:
        with self._lock:
            return list(self._samples)

    def __len__(self) -> int:
        with self._lock:
            return len(self._samples)

    def predict(self, prompt_tokens: int, completion_tokens: int) -> float:
        return _fit(self._snapshot())(prompt_tokens, completion_tokens)

    def target(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        rng: random.Random,
        headroom: float = 0.25,
        quantile: float = 0.95,
    ) -> float:
        """Route-independent padding target: predicted time for these token counts times a
        high quantile of recent residual ratios, times a uniform jitter in [1, 1 + headroom].
        Using the upper tail keeps overflow (responses slower than their target) rare."""
        samples = self._snapshot()
        pred = _fit(samples)  # one fit per response (was one per sample)
        base = pred(prompt_tokens, completion_tokens)
        ratios = [t / p for pt, ct, t in samples if (p := pred(pt, ct)) > 0]
        q = float(np.quantile(ratios, quantile)) if ratios else 1.0
        return max(0.0, base * q * (1.0 + rng.uniform(0.0, headroom)))
