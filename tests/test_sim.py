from litmus.config import LitmusConfig
from litmus.miner.adversarial import (
    Copier,
    Lazy,
    NaiveRepeat,
    OptionalStopper,
    RandomMiner,
    Rotating,
    RutAuditor,
    TimingOnly,
)
from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.prompts import prompt_pool
from litmus.sim.env import LatencyModel, SyntheticWorld
from litmus.sim.run import simulate, summarise

CFG = LitmusConfig(_env_file=None, other_family_enabled=False)
CAL = Calibration(a=-1.0, b=1.0)
WORLD = SyntheticWorld(
    prompts=prompt_pool(seed=0, size=60), latency=LatencyModel(1.78, 0.21, 0.92), shift=-0.4
)


def roster():
    return {
        "honest_a": RutAuditor(CAL),
        "honest_b": RutAuditor(CAL),
        "honest_c": RutAuditor(CAL),
        "lazy": Lazy(),
        "random": RandomMiner(),
        "copier": Copier(),
        "naive_repeat": NaiveRepeat(CAL),
        "timing_only": TimingOnly(),
    }


def test_deterministic_and_ema_frozen_when_not_audited() -> None:
    a = simulate(WORLD, roster(), CFG, epochs=6, seed=7)
    b = simulate(WORLD, roster(), CFG, epochs=6, seed=7)
    assert a.epoch_rows == b.epoch_rows and a.task_rows == b.task_rows
    prev: dict[str, float] = {}
    for r in a.epoch_rows:
        if not r["audited"] and r["miner"] in prev:
            assert r["ema"] == prev[r["miner"]]
        prev[r["miner"]] = r["ema"]
    per_epoch = {}
    for r in a.epoch_rows:
        per_epoch.setdefault(r["epoch"], []).append(r)
    for rows in per_epoch.values():
        assert sum(r["audited"] for r in rows) == CFG.n_max_audited
        assert abs(sum(r["weight"] for r in rows) - 1.0) < 1e-9


def test_fifty_epochs_honest_earn_gamers_dont() -> None:
    res = simulate(WORLD, roster(), CFG, epochs=50, seed=1)
    s = summarise(res)["miners"]
    honest = min(s[h]["final_weight"] for h in ("honest_a", "honest_b", "honest_c"))
    assert honest > 0.15
    # D3: a uniformly random miner ends at ~0 after 50 epochs (EMA of raw skill, clip at weight)
    assert s["random"]["final_ema"] < 0 and s["random"]["final_weight"] == 0.0
    for g in ("lazy", "copier"):
        assert s[g]["final_weight"] < 0.02, g
    for g in ("naive_repeat", "timing_only"):
        assert s[g]["final_weight"] < honest, g


def test_d21_optional_stopping_and_rotation_dont_pay() -> None:
    def total(res, names):
        tail = [r for r in res.epoch_rows if r["epoch"] >= 30 and r["miner"] in names]
        return sum(r["weight"] for r in tail) / 20

    gain_stop, gain_rot = [], []
    for seed in range(4):
        roster = {
            "steady": RutAuditor(CAL),
            "stopper": OptionalStopper(RutAuditor(CAL), 0.25),
            "rot_0": Rotating(RutAuditor(CAL), 0, 3),
            "rot_1": Rotating(RutAuditor(CAL), 1, 3),
            "rot_2": Rotating(RutAuditor(CAL), 2, 3),
            "lazy": Lazy(),
        }
        res = simulate(WORLD, roster, CFG, epochs=50, seed=seed)
        for r in res.epoch_rows:  # offline miners never get weight
            if not r["online"]:
                assert r["weight"] == 0.0
        gain_stop.append(total(res, {"stopper"}) / total(res, {"steady"}))
        gain_rot.append(total(res, {"rot_0", "rot_1", "rot_2"}) / total(res, {"steady"}))
    print("stopper/steady", gain_stop, "rotating3/steady", gain_rot)
    assert sum(gain_stop) / 4 < 1.0  # going dark when lucky earns less than staying online
    assert sum(gain_rot) / 4 < 1.5  # 3 rotating hotkeys ~ one honest stack, not 3x
