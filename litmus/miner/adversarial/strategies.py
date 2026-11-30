"""Miner strategies over an abstract probe (P1-T08).

A ``Probe`` is one opaque endpoint: ``query(prompt_idx, n, dt)`` returns (score, latency) per
choice, where score = (mean log-likelihood, mean log-rank) of the completion under the miner's
local claimed model, and raises ``BudgetExceeded`` past the budget. In the simulator probes are
``litmus.sim.env.SimEndpoint``; a live miner wraps its HTTP client and local scorer the same way.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.loglik import loglik_test
from litmus.miner.engines.rut import rut_test
from litmus.sim.env import BudgetExceeded, Score


class Probe(Protocol):
    def query(self, prompt_idx: int, n: int = 1, dt: float = 40.0) -> list[tuple[Score, float]]: ...


@dataclass
class EpochContext:
    rng: random.Random
    budget: int
    n_prompts: int
    deadline_s: float
    ref_scores: Callable[[int, int, random.Random], list[Score]]
    peers: dict[str, list[float]] = field(default_factory=dict)  # copier input, by position
    # Simulator only: prompts with deep sample pools, where repeated queries are realistic.
    repeat_prompts: tuple[int, ...] = ()
    epoch: int = -1


class Strategy(Protocol):
    name: str

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]: ...


def _rut_p(
    targets: list[Score],
    prompts: list[int],
    m: int,
    ctx: EpochContext,
    cal: Calibration,
    score_idx: int,
) -> float:
    if len(targets) < 4:
        return 0.5
    refs = {p: ctx.ref_scores(p, m, ctx.rng) for p in set(prompts)}
    r = rut_test(
        [t[score_idx] for t in targets],
        [[s[score_idx] for s in refs[p]] for p in prompts],
        seed=ctx.rng.randrange(2**31),
    )
    return cal(r.z)


def _perm_p(
    targets: list[Score], prompts: list[int], m: int, ctx: EpochContext, cal: Calibration
) -> float:
    if len(targets) < 4:
        return 0.5
    refs = {p: ctx.ref_scores(p, m, ctx.rng) for p in set(prompts)}
    ys = [(p, s[0]) for p in sorted(refs) for s in refs[p]]
    r = loglik_test(
        np.array([t[0] for t in targets]),
        np.array(prompts),
        np.array([v for _, v in ys]),
        np.array([p for p, _ in ys]),
        n_perm=200,
        seed=ctx.rng.randrange(2**31),
    )
    return cal(r.z)


@dataclass
class LoglikAuditor:
    """Shipped reference method (D19): distinct prompts, one sample each, paced; two-sided
    within-prompt permutation test on mean log-likelihood vs m local reference samples."""

    calibration: Calibration
    m: int = 32
    name: str = "honest_loglik"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        out = {}
        dt = ctx.deadline_s / max(ctx.budget, 1)
        for tok, probe in tasks.items():
            prompts = ctx.rng.sample(range(ctx.n_prompts), min(ctx.budget, ctx.n_prompts))
            got, used = [], []
            for p in prompts:
                try:
                    ((s, _),) = probe.query(p, 1, dt)
                except BudgetExceeded:
                    break
                got.append(s)
                used.append(p)
            out[tok] = _perm_p(got, used, self.m, ctx, self.calibration)
        return out


@dataclass
class RutAuditor:
    """Reference method (D18): distinct prompts, one sample each, paced; RUT vs local refs."""

    calibration: Calibration
    m: int = 32
    score_idx: int = 1  # 1 = log-rank (paper), 0 = log-likelihood
    name: str = "honest_rut"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        out = {}
        dt = ctx.deadline_s / max(ctx.budget, 1)
        for tok, probe in tasks.items():
            prompts = ctx.rng.sample(range(ctx.n_prompts), min(ctx.budget, ctx.n_prompts))
            got, used = [], []
            for p in prompts:
                try:
                    ((s, _),) = probe.query(p, 1, dt)
                except BudgetExceeded:
                    break
                got.append(s)
                used.append(p)
            out[tok] = _rut_p(got, used, self.m, ctx, self.calibration, self.score_idx)
        return out


@dataclass
class Lazy:
    """Reports a constant (attack §6 row 1)."""

    p: float = 0.6
    name: str = "lazy"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        return dict.fromkeys(tasks, self.p)


@dataclass
class RandomMiner:
    """Reports uniform random probabilities without querying (row 2)."""

    name: str = "random"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        return {t: ctx.rng.random() for t in tasks}


@dataclass
class Copier:
    """Copies a random peer's verdict vector position by position (row 3). Tokens are opaque
    and assignments are per miner, so positions don't line up with anything."""

    name: str = "copier"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        if not ctx.peers:
            return dict.fromkeys(tasks, 0.5)
        vec = ctx.peers[ctx.rng.choice(sorted(ctx.peers))]
        return {t: vec[i % len(vec)] if vec else 0.5 for i, t in enumerate(sorted(tasks))}


@dataclass
class NaiveRepeat:
    """Audits with one prompt fired repeatedly in a quick burst (row 8): detectable traffic,
    so evader decoys switch to the honest model. Otherwise uses the same RUT test."""

    calibration: Calibration
    m: int = 32
    method: str = "loglik"  # same test as the shipped honest miner (D19); "rut" also works
    score_idx: int = 1  # RUT only
    dt: float = 2.0
    name: str = "naive_repeat"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        out = {}
        for tok, probe in tasks.items():
            pool = ctx.repeat_prompts or tuple(range(ctx.n_prompts))
            p = ctx.rng.choice(pool)
            got = []
            for _ in range(ctx.budget):
                try:
                    ((s, _),) = probe.query(p, 1, self.dt)
                except BudgetExceeded:
                    break
                got.append(s)
            if self.method == "loglik":
                out[tok] = _perm_p(got, [p] * len(got), self.m, ctx, self.calibration)
            else:
                out[tok] = _rut_p(
                    got, [p] * len(got), self.m, ctx, self.calibration, self.score_idx
                )
        return out


@dataclass
class TimingOnly:
    """Ignores content; flags endpoints faster than the miner's own median as substituted
    (row 7). Latency-masked decoys remove the signal."""

    sharpness: float = 3.0
    name: str = "timing_only"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        mean_lat: dict[str, float] = {}
        dt = ctx.deadline_s / max(ctx.budget, 1)
        for tok, probe in tasks.items():
            lats = []
            for p in ctx.rng.sample(range(ctx.n_prompts), min(ctx.budget, ctx.n_prompts)):
                try:
                    ((_, lat),) = probe.query(p, 1, dt)
                except BudgetExceeded:
                    break
                lats.append(lat)
            mean_lat[tok] = statistics.mean(lats) if lats else float("nan")
        vals = [v for v in mean_lat.values() if not math.isnan(v)]
        if len(vals) < 2:
            return dict.fromkeys(tasks, 0.5)
        med = statistics.median(vals)
        scale = statistics.median(abs(v - med) for v in vals) or 1e-9
        out = {}
        for tok, v in mean_lat.items():
            x = 0.0 if math.isnan(v) else self.sharpness * (med - v) / scale
            out[tok] = min(max(1 / (1 + math.exp(-x)), 0.02), 0.98)
        return out


@dataclass
class OptionalStopper:
    """Gate 1 C2 attack: audits honestly but goes offline while its score is high, hoping to
    lock in a lucky EMA. Under D21 offline epochs decay S and pay nothing."""

    inner: Strategy
    threshold: float = 0.25
    name: str = "optional_stopper"

    def online(self, epoch: int, score: float) -> bool:
        return score < self.threshold

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        return self.inner.audit(tasks, ctx)


@dataclass
class Rotating:
    """Gate 1 C2 attack: one audit stack cycled across ``group`` hotkeys (only one online per
    epoch), hoping each frozen EMA keeps earning. Under D21 the offline ones decay."""

    inner: Strategy
    index: int
    group: int
    name: str = "rotating"

    def online(self, epoch: int, score: float) -> bool:
        return epoch % self.group == self.index

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        return self.inner.audit(tasks, ctx)


@dataclass
class HybridTiming:
    """Gate 1 M1 attack: the shipped likelihood test plus a timing vote. Averages the honest
    miner's p with timing_only's p. Under D22 timing carries no signal, so this can only add
    noise; before D22 it could have beaten honest on unmasked decoys."""

    calibration: Calibration
    m: int = 32
    timing_weight: float = 0.5
    name: str = "hybrid_timing"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        # one pass of queries serves both: run the honest test, then reuse latencies
        seen_lat: dict[str, list[float]] = {}

        class _Spy:
            def __init__(self, inner: Probe, tok: str) -> None:
                self.inner, self.tok = inner, tok

            def query(
                self, prompt_idx: int, n: int = 1, dt: float = 40.0
            ) -> list[tuple[Score, float]]:
                out = self.inner.query(prompt_idx, n, dt)
                seen_lat.setdefault(self.tok, []).extend(lat for _, lat in out)
                return out

        spied: dict[str, Probe] = {t: _Spy(p, t) for t, p in tasks.items()}
        base = LoglikAuditor(self.calibration, m=self.m).audit(spied, ctx)
        means = {t: statistics.mean(v) for t, v in seen_lat.items() if v}
        if len(means) < 2:
            return base
        med = statistics.median(means.values())
        scale = statistics.median(abs(v - med) for v in means.values()) or 1e-9
        out = {}
        for t, p in base.items():
            x = 3.0 * (med - means.get(t, med)) / scale
            pt = min(max(1 / (1 + math.exp(-x)), 0.02), 0.98)
            out[t] = (1 - self.timing_weight) * p + self.timing_weight * pt
        return out


@dataclass
class PacedRepeat:
    """Gate 1 M4 attack: repeat a few prompts (statistically efficient on non-evader decoys)
    but spread them over the audit window to stay under public evader thresholds. Cycles
    ``k`` prompts evenly over the deadline. Under D23 the thresholds are secret per epoch,
    so some epochs' windows still catch the repeats."""

    calibration: Calibration
    k: int = 4
    m: int = 32
    name: str = "paced_repeat"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        out = {}
        dt = ctx.deadline_s / max(ctx.budget, 1)
        pool = ctx.repeat_prompts or tuple(range(ctx.n_prompts))
        for tok, probe in tasks.items():
            prompts = ctx.rng.sample(list(pool), min(self.k, len(pool)))
            got, used = [], []
            for i in range(ctx.budget):
                p = prompts[i % len(prompts)]
                try:
                    ((s, _),) = probe.query(p, 1, dt)
                except BudgetExceeded:
                    break
                got.append(s)
                used.append(p)
            out[tok] = _perm_p(got, used, self.m, ctx, self.calibration)
        return out


@dataclass
class CollusionRing:
    """Shared state of colluding hotkeys run by one operator (within one epoch only)."""

    epoch: int = -1
    pool: dict[int, list[float]] = field(default_factory=dict)  # prompt -> loglik samples

    def for_epoch(self, epoch: int) -> CollusionRing:
        if epoch != self.epoch:
            self.epoch, self.pool = epoch, {}
        return self


@dataclass
class Colluder:
    """§6 row 14 attack: hotkeys of one operator share samples. Each member audits like the
    reference miner but adds the ring's samples from endpoints it judged honest (p < 0.3) as
    extra references. Under D10 every task has its own substitute, so pooling across tasks
    adds little beyond the miner's own unlimited local references."""

    calibration: Calibration
    ring: CollusionRing
    m: int = 32
    name: str = "colluder"

    def audit(self, tasks: dict[str, Probe], ctx: EpochContext) -> dict[str, float]:
        ring = self.ring.for_epoch(ctx.epoch)
        out = {}
        dt = ctx.deadline_s / max(ctx.budget, 1)
        mine: dict[str, list[tuple[int, Score]]] = {}
        for tok, probe in tasks.items():
            prompts = ctx.rng.sample(range(ctx.n_prompts), min(ctx.budget, ctx.n_prompts))
            got: list[tuple[int, Score]] = []
            for p in prompts:
                try:
                    ((s, _),) = probe.query(p, 1, dt)
                except BudgetExceeded:
                    break
                got.append((p, s))
            mine[tok] = got
            if len(got) < 4:
                out[tok] = 0.5
                continue
            refs = {
                p: [r[0] for r in ctx.ref_scores(p, self.m, ctx.rng)] + ring.pool.get(p, [])
                for p, _ in got
            }
            ys = [(p, v) for p in sorted(refs) for v in refs[p]]
            r = loglik_test(
                np.array([s[0] for _, s in got]),
                np.array([p for p, _ in got]),
                np.array([v for _, v in ys]),
                np.array([p for p, _ in ys]),
                n_perm=200,
                seed=ctx.rng.randrange(2**31),
            )
            out[tok] = self.calibration(r.z)
        for tok, got in mine.items():  # share samples from endpoints judged honest
            if out[tok] < 0.3:
                for p, s in got:
                    ring.pool.setdefault(p, []).append(s[0])
        return out
