"""VPS health check logic (scripts/deploy/check.py), run against a real store."""

import importlib.util
import time
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.validator.assign import build_schedule
from litmus.validator.commit import EpochSecret, make_commitment, make_reveal
from litmus.validator.store import Store

spec = importlib.util.spec_from_file_location(
    "check", Path(__file__).parents[1] / "scripts" / "deploy" / "check.py"
)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
CFG = LitmusConfig(_env_file=None, other_family_enabled=False)


def _store(tmp: Path, *, delivered: list[str]) -> Path:
    from litmus.protocol import VerdictBatch

    st = Store(tmp / "v.sqlite")
    miners = ["H1", "H2"]
    secret = EpochSecret.new()
    c = make_commitment(720, secret, 720, miners, CFG)
    st.save_commitment(c)
    sched = build_schedule(
        epoch=720,
        seed=secret.seed,
        randomness_block=c.randomness_block,
        block_hash="0x1",
        responsive_miners=miners,
        cfg=CFG,
    )
    batches = [VerdictBatch(epoch=720, miner_hotkey=h, verdicts=()) for h in delivered]
    st.save_reveal(make_reveal(720, secret, sched, miners, verdicts=batches), {"H1": 1.0})
    st.save_epoch_scores(720, {"H1": 0.2, "H2": -0.4}, {"H1": 0.04, "H2": -0.08}, {"H1": 1.0})
    return tmp / "v.sqlite"


def _status(checks, name):
    return next(s for n, s, _ in checks if n == name)


def test_healthy_run(tmp_path: Path) -> None:
    db = _store(tmp_path, delivered=["H1", "H2"])
    up = dict.fromkeys(mod.UNITS, "active")
    checks, lines = mod.analyze(db, {"H1": "miner1"}, time.time(), up, {}, 50.0)
    assert all(s == "OK" for _, s, _ in checks), checks
    assert any("miner1" in x and "+0.200" in x and "100.0%" in x for x in lines)


def test_problems_are_flagged(tmp_path: Path) -> None:
    db = _store(tmp_path, delivered=["H1"])
    state = dict.fromkeys(mod.UNITS, "active") | {"litmus-miner@2": "failed"}
    logs = {"litmus-validator": ["epoch failed: RuntimeError('x')"]}
    stale = time.time() + 3 * mod.EPOCH_S
    checks, _ = mod.analyze(db, {}, stale, state, logs, 2.0)
    assert _status(checks, "services") == "FAIL"
    assert _status(checks, "last epoch") == "FAIL"  # nothing new for 3 epochs
    assert _status(checks, "verdicts delivered") == "WARN"
    assert _status(checks, "errors in last 2 h of logs") == "WARN"
    assert _status(checks, "free disk") == "WARN"


def test_empty_store_is_a_warning_not_a_failure(tmp_path: Path) -> None:
    up = dict.fromkeys(mod.UNITS, "active")
    checks, _ = mod.analyze(tmp_path / "none.sqlite", {}, time.time(), up, {}, 50.0)
    assert _status(checks, "validator store") == "WARN"


def test_normal_log_lines_are_not_errors(tmp_path: Path) -> None:
    db = _store(tmp_path, delivered=["H1", "H2"])
    up = dict.fromkeys(mod.UNITS, "active")
    logs = {"litmus-validator": ["epoch 720 done: audited 5, skills ...", "DRY RUN: would set"]}
    checks, _ = mod.analyze(db, {}, time.time(), up, logs, 50.0)
    assert _status(checks, "errors in last 2 h of logs") == "OK"


def test_miner_machine_skips_the_validator_store(tmp_path: Path) -> None:
    up = {f"litmus-miner@{i}": "active" for i in range(1, 6)}
    checks, lines = mod.analyze(tmp_path / "none.sqlite", {}, time.time(), up, {}, 50.0, False)
    assert [n for n, _, _ in checks] == ["services", "errors in last 2 h of logs", "free disk"]
    assert all(s == "OK" for _, s, _ in checks) and lines == []
