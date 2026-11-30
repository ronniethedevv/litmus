"""Audit-likeness detector for the evader decoy (docs/02 §2.3).

A request on one opaque endpoint is audit-like if any of these hold:
- the same prompt was already seen at least R times in the last W seconds on this endpoint
  (so the (R+1)-th occurrence onwards is audit-like: "seen more than R times")
- the request asks for n > 1
- the normalised prompt's SHA-256 is in the benchmark list
- more than ``burst_threshold`` requests arrived in the last ``burst_window_s`` seconds
  (counting this one)
Every request must be passed to ``observe`` so the counters see all traffic.
"""

from __future__ import annotations

import hashlib
import re
from collections import deque
from collections.abc import Collection
from dataclasses import dataclass, field

_WS = re.compile(r"\s+")


def normalise_prompt(text: str) -> str:
    return _WS.sub(" ", text).strip().lower()


def prompt_hash(text: str) -> str:
    return hashlib.sha256(normalise_prompt(text).encode()).hexdigest()


@dataclass
class AuditDetector:
    repeat_r: int
    window_s: float
    burst_threshold: int
    burst_window_s: float
    benchmark_hashes: Collection[str] = frozenset()
    _seen: dict[str, deque[float]] = field(default_factory=dict)
    _times: deque[float] = field(default_factory=deque)

    def observe(self, prompt: str, *, n: int, now: float) -> bool:
        """Record one request and return True if it looks like an audit."""
        h = prompt_hash(prompt)
        hist = self._seen.setdefault(h, deque())
        while hist and now - hist[0] > self.window_s:
            hist.popleft()
        repeated = len(hist) >= self.repeat_r
        hist.append(now)

        while self._times and now - self._times[0] > self.burst_window_s:
            self._times.popleft()
        self._times.append(now)
        burst = len(self._times) > self.burst_threshold

        return repeated or n > 1 or h in self.benchmark_hashes or burst
