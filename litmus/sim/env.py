"""Simulated audit environment (P1-T08/T09).

Endpoints answer with per-sample scores (mean log-likelihood, mean log-rank) under the claimed
model, drawn from real-model sample banks (scripts/build_*_banks.py + score_banks_rut.py), so
simulated detection power is grounded in measurements. Decoy routing reuses production code:
the evader uses the real ``AuditDetector``, mixed routing a per-task RNG. Latency follows the
measured honest profile and substitute/honest ratio (results/*_latency_mask.json).
``SyntheticWorld`` replaces the banks with Gaussian scores for fast tests.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from litmus.decoys.evader import AuditDetector
from litmus.protocol import ScheduleEntry, Variant

Score = tuple[float, float]  # (mean log-likelihood, mean log-rank)


class BudgetExceeded(Exception):
    pass


class Source(Protocol):
    def sample(self, prompt_idx: int, rng: random.Random) -> Score: ...


@dataclass
class BankSource:
    by_p: dict[int, list[Score]]
    # Pooled deep samples of this source's type for repeat prompts (see build_repeat_banks.py):
    # 2 samples per prompt per instance can't simulate one prompt asked ~30 times.
    deep: dict[int, list[Score]] | None = None

    def sample(self, prompt_idx: int, rng: random.Random) -> Score:
        if self.deep is not None and prompt_idx in self.deep:
            return rng.choice(self.deep[prompt_idx])
        return rng.choice(self.by_p[prompt_idx])


@dataclass
class GaussSource:
    shift: float
    sd: float = 0.2

    def sample(self, prompt_idx: int, rng: random.Random) -> Score:
        base = -2.0 + 0.3 * ((prompt_idx * 7919) % 11) / 11  # prompt-specific level
        ll = rng.gauss(base + self.shift, self.sd)
        return ll, -ll / 2.0


@dataclass
class LatencyModel:
    honest_mean: float
    honest_sd: float
    substitute_ratio: float  # unmasked substitute latency / honest (pre-D22 measurements)
    # D22: measured latencies of padded responses, pooled over all decoy types. When set, every
    # response's latency is drawn from it regardless of variant: on the real model, padded
    # latency per generated token differs by about 2% across types
    # (results/2026-11-30_latency_pad.json), so timing carries no usable variant signal.
    pooled: tuple[float, ...] = ()

    def draw(self, honest: bool, masked: bool, rng: random.Random) -> float:
        if self.pooled:
            return rng.choice(self.pooled)
        t = max(0.05, rng.gauss(self.honest_mean, self.honest_sd))
        return t if honest or masked else t * self.substitute_ratio


@dataclass
class SimEndpoint:
    """One opaque (miner, task) endpoint as the gateway would serve it."""

    entry: ScheduleEntry
    honest: Source
    substitute: Source | None
    prompts: list[str]
    budget: int
    latency: LatencyModel
    detector: AuditDetector | None
    rng: random.Random
    used: int = 0
    clock: float = 0.0
    served_honest: list[bool] = field(default_factory=list)

    def query(self, prompt_idx: int, n: int = 1, dt: float = 40.0) -> list[tuple[Score, float]]:
        """``dt`` seconds since the previous request (pacing); returns (score, latency) per
        choice. Raises BudgetExceeded like the gateway's 429."""
        if self.used + n > self.budget:
            raise BudgetExceeded
        self.used += n
        self.clock += dt
        v = self.entry.variant
        audit_like = False
        if self.detector is not None:
            audit_like = self.detector.observe(self.prompts[prompt_idx], n=n, now=self.clock)
        out = []
        for _ in range(n):
            if v is Variant.HONEST:
                honest = True
            elif v is Variant.MIXED:
                assert self.entry.mixed_p is not None
                honest = self.rng.random() >= self.entry.mixed_p
            elif v is Variant.EVADER:
                honest = audit_like
            else:
                honest = False
            src = self.honest if honest or self.substitute is None else self.substitute
            self.served_honest.append(honest)
            lat = self.latency.draw(honest, self.entry.latency_masked, self.rng)
            out.append((src.sample(prompt_idx, self.rng), lat))
        return out


class World(Protocol):
    prompts: list[str]
    latency: LatencyModel

    def ref_scores(self, prompt_idx: int, m: int, rng: random.Random) -> list[Score]: ...

    def endpoint(
        self, entry: ScheduleEntry, budget: int, detector: AuditDetector | None, rng: random.Random
    ) -> SimEndpoint: ...


def _sources_for(
    entry: ScheduleEntry,
    honest: list[Source],
    perturbed: dict[float, list[Source]],
    quantized: list[Source],
    ladder: tuple[float, ...],
    rng: random.Random,
) -> tuple[Source, Source | None]:
    h = rng.choice(honest)
    v = entry.variant
    if v is Variant.HONEST:
        return h, None
    assert entry.lora_seed is not None
    if v is Variant.PERTURBED:
        b = ladder[entry.lora_seed % len(ladder)]
        return h, rng.choice(perturbed[b])
    return h, rng.choice(quantized)  # quantized, mixed, evader, other_family -> quant rung


def split_of(stems: dict[str, dict[str, object]]) -> dict[str, str]:
    """Deterministic calibration/simulation split of bank instances (Gate 1 review M3).

    Within each group (honest; perturbed per b_std; quantized per quant mix), sorted members
    alternate cal/sim. Quantized instances are grouped by mix first, and whole mixes alternate,
    so no quant mix appears on both sides. Returns stem -> "cal" | "sim"."""
    groups: dict[str, list[str]] = defaultdict(list)
    mixes: dict[str, list[str]] = defaultdict(list)
    for stem, meta in stems.items():
        kind = str(meta["kind"])
        if kind == "quantized":
            mixes[stem.rsplit("_", 1)[0]].append(stem)
        elif kind == "perturbed":
            groups[f"perturbed_{meta['b_std']}"].append(stem)
        elif kind == "honest":
            groups["honest"].append(stem)
    out: dict[str, str] = {}
    for members in groups.values():
        for i, stem in enumerate(sorted(members)):
            out[stem] = "cal" if i % 2 == 0 else "sim"
    # balance quantized mixes by base type, alternating within each base
    by_base: dict[str, list[str]] = defaultdict(list)
    for mix, members in mixes.items():
        base = str(stems[members[0]].get("base") or "Q3_K_M")  # pilot mix: Q3_K_M base
        by_base[base].append(mix)
    for mixes_of_base in by_base.values():
        for i, mix in enumerate(sorted(mixes_of_base)):
            for stem in mixes[mix]:
                out[stem] = "cal" if i % 2 == 0 else "sim"
    return out


@dataclass
class BankWorld:
    """Endpoints backed by scored real-model sample banks."""

    prompts: list[str]
    latency: LatencyModel
    ladder: tuple[float, ...]
    honest: list[Source]
    perturbed: dict[float, list[Source]]
    quantized: list[Source]
    refs: dict[int, list[Score]]
    repeat_prompts: tuple[int, ...] = ()

    @classmethod
    def load(
        cls,
        banks: str | Path,
        latency_json: str | Path,
        ladder: tuple[float, ...],
        repeat_banks: str | Path | None = None,
        split: str | None = None,
    ) -> BankWorld:
        """``split`` = "sim" or "cal" keeps only that half of the decoy instances (M3)."""
        banks = Path(banks)
        sc = json.loads((banks / "scores.json").read_text())
        prompts = json.loads((banks / "prompts.json").read_text())
        refs: dict[int, list[Score]] = defaultdict(list)
        honest: list[Source] = []
        perturbed: dict[float, list[Source]] = defaultdict(list)
        quantized: list[Source] = []
        metas = {}
        for stem in sc:
            d0 = json.loads((banks / f"{stem}.json").read_text())
            metas[stem] = {k: v for k, v in d0.items() if k != "samples"}
        halves = split_of(metas) if split else {}
        for stem, s in sc.items():
            d = json.loads((banks / f"{stem}.json").read_text())
            pairs = list(zip(s["ll"], s["lr"], strict=True))
            if d["kind"] == "ref":
                for smp, pr in zip(d["samples"], pairs, strict=True):
                    refs[smp["prompt_idx"]].append(pr)
                continue
            if split and halves.get(stem) != split:
                continue
            by_p: dict[int, list[Score]] = defaultdict(list)
            for smp, pr in zip(d["samples"], pairs, strict=True):
                by_p[smp["prompt_idx"]].append(pr)
            src = BankSource(dict(by_p))
            if d["kind"] == "honest":
                honest.append(src)
            elif d["kind"] == "perturbed" and d["b_std"] in ladder:
                perturbed[d["b_std"]].append(src)
            elif d["kind"] == "quantized":
                quantized.append(src)
        repeat_prompts: tuple[int, ...] = ()
        if repeat_banks is not None and (Path(repeat_banks) / "scores.json").exists():
            rb = Path(repeat_banks)
            rsc = json.loads((rb / "scores.json").read_text())
            pools: dict[str, dict[int, list[Score]]] = defaultdict(lambda: defaultdict(list))
            for stem, s in rsc.items():
                d = json.loads((rb / f"{stem}.json").read_text())
                key = d["kind"] if d["kind"] != "perturbed" else f"perturbed_{d['b_std']}"
                pairs = list(zip(s["ll"], s["lr"], strict=True))
                for smp, pr in zip(d["samples"], pairs, strict=True):
                    pools[key][smp["prompt_idx"]].append(pr)

            def attach(sources: list[Source], key: str) -> None:
                for one in sources:
                    assert isinstance(one, BankSource)
                    one.deep = dict(pools[key])

            attach(honest, "honest")
            for b, srcs in perturbed.items():
                attach(srcs, f"perturbed_{b}")
            attach(quantized, "quantized")
            repeat_prompts = tuple(sorted(pools["honest"]))
        lat = json.loads(Path(latency_json).read_text())
        m, sd = lat["mean_latency_s"], lat["stdev_latency_s"]
        subs = [k for k in m if k != "honest"]
        ratio = sum(m[k] for k in subs) / (len(subs) * m["honest"])
        pooled = tuple(t for v in lat.get("latencies_s", {}).values() for t in v)
        return cls(
            prompts,
            LatencyModel(m["honest"], sd["honest"], ratio, pooled),
            ladder,
            honest,
            dict(perturbed),
            quantized,
            dict(refs),
            repeat_prompts,
        )

    def ref_scores(self, prompt_idx: int, m: int, rng: random.Random) -> list[Score]:
        return rng.sample(self.refs[prompt_idx], m)

    def endpoint(
        self, entry: ScheduleEntry, budget: int, detector: AuditDetector | None, rng: random.Random
    ) -> SimEndpoint:
        h, s = _sources_for(entry, self.honest, self.perturbed, self.quantized, self.ladder, rng)
        return SimEndpoint(
            entry, h, s, self.prompts, budget, self.latency, detector, random.Random(rng.random())
        )


@dataclass
class SyntheticWorld:
    """Gaussian stand-in for tests: substitutes shift the log-likelihood by ``shift``."""

    prompts: list[str]
    latency: LatencyModel
    shift: float = -0.3
    ladder: tuple[float, ...] = (0.02, 0.05)

    def ref_scores(self, prompt_idx: int, m: int, rng: random.Random) -> list[Score]:
        return [GaussSource(0.0).sample(prompt_idx, rng) for _ in range(m)]

    def endpoint(
        self, entry: ScheduleEntry, budget: int, detector: AuditDetector | None, rng: random.Random
    ) -> SimEndpoint:
        sub = None if entry.variant is Variant.HONEST else GaussSource(self.shift)
        return SimEndpoint(
            entry,
            GaussSource(0.0),
            sub,
            self.prompts,
            budget,
            self.latency,
            detector,
            random.Random(rng.random()),
        )
