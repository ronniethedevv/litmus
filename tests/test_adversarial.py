import random
import statistics

from litmus.config import LitmusConfig
from litmus.decoys.evader import AuditDetector
from litmus.miner.adversarial import (
    Copier,
    EpochContext,
    Lazy,
    LoglikAuditor,
    NaiveRepeat,
    RandomMiner,
    RutAuditor,
    TimingOnly,
)
from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.prompts import prompt_pool
from litmus.protocol import ScheduleEntry, Variant
from litmus.sim.env import LatencyModel, SyntheticWorld

CFG = LitmusConfig(_env_file=None)
CAL = Calibration(a=-1.0, b=1.0)
WORLD = SyntheticWorld(
    prompts=prompt_pool(seed=0, size=60), latency=LatencyModel(1.78, 0.21, 0.92), shift=-0.4
)


def _detector() -> AuditDetector:
    return AuditDetector(
        CFG.evader_repeat_r,
        CFG.evader_window_s,
        CFG.evader_burst_threshold(),
        CFG.evader_burst_window_s,
    )


def _tasks(variants: list[tuple[Variant, bool]], seed: int):
    rng = random.Random(seed)
    tasks, eps = {}, {}
    for i, (v, masked) in enumerate(variants):
        kw: dict[str, object] = (
            {} if v is Variant.HONEST else {"lora_seed": 100 + i, "latency_masked": masked}
        )
        if v is Variant.MIXED:
            kw["mixed_p"] = 0.5
        e = ScheduleEntry(token=f"tok{i:03d}" + "x" * 16, miner_hotkey="m", variant=v, **kw)
        ep = WORLD.endpoint(e, CFG.budget_b, _detector() if v is Variant.EVADER else None, rng)
        tasks[e.token] = ep
        eps[e.token] = (v, masked, ep)
    return tasks, eps


def _ctx(seed: int, peers: dict[str, list[float]] | None = None) -> EpochContext:
    return EpochContext(
        rng=random.Random(seed),
        budget=CFG.budget_b,
        n_prompts=60,
        deadline_s=CFG.audit_deadline_s,
        ref_scores=WORLD.ref_scores,
        peers=peers or {},
    )


MIX = [(Variant.HONEST, False)] * 4 + [
    (Variant.QUANTIZED, False),
    (Variant.PERTURBED, True),
    (Variant.MIXED, False),
    (Variant.EVADER, False),
]


def test_every_strategy_runs_and_stays_in_budget() -> None:
    strategies = [
        LoglikAuditor(CAL),
        RutAuditor(CAL),
        Lazy(),
        RandomMiner(),
        Copier(),
        NaiveRepeat(CAL),
        NaiveRepeat(CAL, method="rut"),
        TimingOnly(),
    ]
    for k, s in enumerate(strategies):
        tasks, eps = _tasks(MIX, seed=k)
        out = s.audit(tasks, _ctx(k, peers={"p1": [0.1, 0.9]}))
        assert set(out) == set(tasks), s.name
        assert all(0.0 <= p <= 1.0 for p in out.values()), s.name
        assert all(ep.used <= CFG.budget_b for _, _, ep in eps.values())


def test_honest_auditor_separates_substitutes() -> None:
    hon, sub = [], []
    for seed in range(6):
        tasks, eps = _tasks(MIX, seed)
        out = RutAuditor(CAL).audit(tasks, _ctx(seed))
        for tok, (v, _, _) in eps.items():
            (hon if v is Variant.HONEST else sub).append(out[tok])
    assert statistics.mean(sub) > statistics.mean(hon) + 0.2


def test_lazy_random_copier() -> None:
    tasks, _ = _tasks(MIX, 0)
    assert set(Lazy().audit(tasks, _ctx(0)).values()) == {0.6}
    r = RandomMiner().audit(tasks, _ctx(1))
    assert len(set(r.values())) == len(tasks)
    c = Copier().audit(tasks, _ctx(2, peers={"peer": [0.11, 0.22, 0.33]}))
    assert sorted(set(c.values())) == [0.11, 0.22, 0.33]
    assert set(Copier().audit(tasks, _ctx(3)).values()) == {0.5}  # no peers


def test_naive_repeat_trips_the_evader_and_scores_it_lower() -> None:
    naive, stealth = [], []
    for seed in range(8):
        tasks, eps = _tasks([(Variant.EVADER, False)] * 3, seed)
        out = NaiveRepeat(CAL).audit(tasks, _ctx(seed))
        for _, _, ep in eps.values():
            assert ep.served_honest[:3] == [False] * 3 and all(ep.served_honest[3:])
        naive.extend(out.values())
        tasks2, eps2 = _tasks([(Variant.EVADER, False)] * 3, seed + 100)
        stealth.extend(RutAuditor(CAL).audit(tasks2, _ctx(seed)).values())
        assert all(not any(ep.served_honest) for _, _, ep in eps2.values())
    assert statistics.mean(stealth) > statistics.mean(naive) + 0.2


def test_timing_only_works_unmasked_and_fails_masked() -> None:
    def gap(masked: bool) -> float:
        hon, sub = [], []
        for seed in range(8):
            variants = [(Variant.HONEST, False)] * 4 + [(Variant.QUANTIZED, masked)] * 4
            tasks, eps = _tasks(variants, seed)
            out = TimingOnly().audit(tasks, _ctx(seed))
            for tok, (v, _, _) in eps.items():
                (hon if v is Variant.HONEST else sub).append(out[tok])
        return statistics.mean(sub) - statistics.mean(hon)

    assert gap(masked=False) > 0.3
    assert abs(gap(masked=True)) < 0.15


def test_strategies_on_real_model_banks() -> None:
    """Same strategies on endpoints backed by scored real-model banks (BankWorld). Runs once
    scripts/build_full_banks.py + score_banks_rut.py have produced models/tmp/banks_full."""
    from pathlib import Path

    import pytest

    from litmus.sim.env import BankWorld

    banks = Path("models/tmp/banks_full")
    lat = sorted(Path("results").glob("*_latency_mask.json"))
    if not (banks / "scores.json").exists() or not lat:
        pytest.skip("scored banks not present")
    world = BankWorld.load(banks, lat[-1], CFG.perturbed_b_stds)
    ready = (
        world.honest
        and world.quantized
        and all(world.perturbed.get(b) for b in CFG.perturbed_b_stds)
        and len(world.refs) == len(world.prompts)
        and all(len(v) >= 32 for v in world.refs.values())
    )
    if not ready:
        pytest.skip("banks not fully scored yet")
    rng = random.Random(0)
    tasks = {}
    for i, (v, masked) in enumerate(MIX):
        kw: dict[str, object] = (
            {} if v is Variant.HONEST else {"lora_seed": i, "latency_masked": masked}
        )
        if v is Variant.MIXED:
            kw["mixed_p"] = 0.5
        e = ScheduleEntry(token=f"bank{i:03d}" + "x" * 16, miner_hotkey="m", variant=v, **kw)
        tasks[e.token] = world.endpoint(
            e, CFG.budget_b, _detector() if v is Variant.EVADER else None, rng
        )
    ctx = EpochContext(
        rng=random.Random(1),
        budget=CFG.budget_b,
        n_prompts=len(world.prompts),
        deadline_s=CFG.audit_deadline_s,
        ref_scores=world.ref_scores,
    )
    for s in (RutAuditor(CAL), Lazy(), RandomMiner(), Copier(), NaiveRepeat(CAL), TimingOnly()):
        out = s.audit(dict(tasks), ctx)
        assert set(out) == set(tasks) and all(0 <= p <= 1 for p in out.values())


def test_shipped_loglik_auditor_separates_substitutes() -> None:
    hon, sub = [], []
    for seed in range(6):
        tasks, eps = _tasks(MIX, seed)
        out = LoglikAuditor(CAL).audit(tasks, _ctx(seed))
        for tok, (v, _, _) in eps.items():
            (hon if v is Variant.HONEST else sub).append(out[tok])
    assert statistics.mean(sub) > statistics.mean(hon) + 0.2


def test_d22_hybrid_timing_gains_nothing_when_latency_is_pooled() -> None:
    import math

    from litmus.miner.adversarial import HybridTiming

    pooled_rng = random.Random(9)
    pooled = tuple(max(0.05, pooled_rng.gauss(2.8, 0.3)) for _ in range(500))
    world = SyntheticWorld(
        prompts=WORLD.prompts, latency=LatencyModel(2.8, 0.3, 0.92, pooled), shift=-0.4
    )

    def mean_ll(strategy: object) -> float:
        lls = []
        for seed in range(6):
            rng = random.Random(seed)
            tasks, labels = {}, {}
            for i, (v, _) in enumerate(MIX):
                kw: dict[str, object] = {} if v is Variant.HONEST else {"lora_seed": i}
                if v is Variant.MIXED:
                    kw["mixed_p"] = 0.5
                e = ScheduleEntry(token=f"h{i:03d}" + "x" * 16, miner_hotkey="m", variant=v, **kw)
                tasks[e.token] = world.endpoint(e, CFG.budget_b, None, rng)
                labels[e.token] = int(e.label or 0)
            ctx = EpochContext(
                rng=random.Random(seed),
                budget=CFG.budget_b,
                n_prompts=60,
                deadline_s=CFG.audit_deadline_s,
                ref_scores=world.ref_scores,
            )
            out = strategy.audit(tasks, ctx)  # type: ignore[attr-defined]
            for t, p in out.items():
                q = min(max(p, 0.02), 0.98)
                lls.append(-math.log(q if labels[t] else 1 - q))
        return sum(lls) / len(lls)

    assert mean_ll(HybridTiming(CAL)) >= mean_ll(LoglikAuditor(CAL)) - 0.02
