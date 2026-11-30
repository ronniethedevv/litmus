"""Latency masking for ``latency_masked`` decoys (docs/02 §2.1, §6 row 7).

The profile is learned online from this epoch's honest generations (warmed up at epoch load),
so no latency constants are assumed. A masked response is padded so its generation time
matches a sample from the honest profile for the same token counts:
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

    def target(self, prompt_tokens: int, completion_tokens: int, rng: random.Random) -> float:
        base = self.predict(prompt_tokens, completion_tokens)
        pt, ct, t = rng.choice(list(self._samples))
        pred = self.predict(pt, ct)
        ratio = t / pred if pred > 0 else 1.0
        return max(0.0, base * ratio)
