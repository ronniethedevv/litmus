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
from collections import deque
from dataclasses import dataclass, field

import numpy as np


@dataclass
class LatencyProfile:
    window: int = 200
    _samples: deque[tuple[int, int, float]] = field(default_factory=deque)

    def add(self, prompt_tokens: int, completion_tokens: int, seconds: float) -> None:
        self._samples.append((prompt_tokens, completion_tokens, seconds))
        while len(self._samples) > self.window:
            self._samples.popleft()

    def __len__(self) -> int:
        return len(self._samples)

    def predict(self, prompt_tokens: int, completion_tokens: int) -> float:
        """Least squares t = a + b*prompt + c*completion when well-posed and non-negative,
        else a per-completion-token ratio."""
        if not self._samples:
            raise ValueError("no honest latency samples yet")
        s = np.array(self._samples, dtype=float)
        if len(s) >= 6:
            x = np.column_stack([np.ones(len(s)), s[:, 0], s[:, 1]])
            coef, *_ = np.linalg.lstsq(x, s[:, 2], rcond=None)
            if np.all(coef >= 0):
                return float(coef @ np.array([1.0, prompt_tokens, completion_tokens]))
        per_tok = float(np.median(s[:, 2] / (1.0 + s[:, 1])))
        return per_tok * (1.0 + completion_tokens)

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
        base = self.predict(prompt_tokens, completion_tokens)
        ratios = []
        for pt, ct, t in self._samples:
            pred = self.predict(pt, ct)
            if pred > 0:
                ratios.append(t / pred)
        q = float(np.quantile(ratios, quantile)) if ratios else 1.0
        return max(0.0, base * q * (1.0 + rng.uniform(0.0, headroom)))
