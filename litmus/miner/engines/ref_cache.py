"""The miner's precomputed reference samples from its local copy of the claimed model
(docs/02 §8, D4): built offline once, so audit time is spent only on endpoint queries."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RefCache:
    prompts: list[str]
    samples: dict[str, list[list[int]]] = field(default_factory=dict)  # prompt -> token ids
    # prompt -> mean log-likelihood of each sample under the local model (D19 test)
    ll: dict[str, list[float]] = field(default_factory=dict)
    temperature: float = 0.7
    max_tokens: int = 32

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.__dict__))

    @classmethod
    def load(cls, path: str | Path) -> RefCache:
        return cls(**json.loads(Path(path).read_text()))

    @classmethod
    def build(
        cls,
        prompts: list[str],
        generate: Callable[[str], list[int]],
        per_prompt: int,
        *,
        temperature: float,
        max_tokens: int,
    ) -> RefCache:
        """``generate(prompt)`` returns the token ids of one local sample at the audit's
        sampling settings (temperature = gateway floor T_min, max_tokens = cap)."""
        cache = cls(prompts=list(prompts), temperature=temperature, max_tokens=max_tokens)
        for p in prompts:
            cache.samples[p] = [generate(p) for _ in range(per_prompt)]
        return cache

    def with_scores(self, score_tokens: Callable[[str, list[int]], float]) -> RefCache:
        """Score every cached sample once (offline) for the likelihood test (D19)."""
        self.ll = {p: [score_tokens(p, t) for t in toks] for p, toks in self.samples.items()}
        return self
