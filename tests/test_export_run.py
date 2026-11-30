"""P3-T04: the testnet export reads the validator store and metagraph snapshots."""

import importlib.util
import json
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.validator.commit import EpochSecret, make_commitment
from litmus.validator.store import Store

spec = importlib.util.spec_from_file_location(
    "export_run", Path(__file__).parents[1] / "scripts" / "deploy" / "export_run.py"
)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_export_writes_epochs_incentive_trail_and_summary(tmp_path: Path) -> None:
    home = tmp_path / "litmus"
    home.mkdir()
    (home / "addresses.json").write_text(
        json.dumps({"coldkey": "C", "owner": "O", "miner1": "H1", "miner5": "L5"})
    )
    store = Store(home / "validator.sqlite")
    cfg = LitmusConfig(_env_file=None)
    for e in (720, 1080):
        store.save_commitment(make_commitment(e, EpochSecret.new(), e, ["H1", "L5"], cfg))
        store.save_epoch_scores(e, {"H1": 0.3, "L5": -0.1}, {"H1": 0.06, "L5": 0.0}, {"H1": 1.0})
    snap = {
        "time_utc": "2026-12-20T10:00:00+00:00",
        "block": 1,
        "netuid": 42,
        "owner_hotkey": "O",
        "neurons": [
            {"uid": 1, "hotkey": "H1", "incentive": 0.9, "emission_alpha": 1.0},
            {"uid": 2, "hotkey": "L5", "incentive": 0.0, "emission_alpha": 0.0},
            {"uid": 3, "hotkey": "STRANGER", "incentive": 0.1, "emission_alpha": 0.1},
        ],
    }
    (home / "metagraph.jsonl").write_text(json.dumps(snap) + "\n")
    s = mod.export(home, tmp_path / "out", "2026-12-20")
    assert s["LIVE_TESTNET"] and s["epochs"] == 2 and s["netuid"] == 42
    assert s["neurons"]["miner1"]["mean_skill"] == 0.3
    assert s["neurons"]["miner1"]["mean_incentive_last_24h"] == 0.9
    assert s["neurons"]["miner5"]["role"] == "lazy" and s["neurons"]["owner"]["role"] == "owner"
    inc = (tmp_path / "out" / "2026-12-20_testnet_incentive.csv").read_text()
    assert "STRANGER" not in inc  # only our own neurons
    trail = (tmp_path / "out" / "2026-12-20_testnet_audit_trail.jsonl").read_text().splitlines()
    assert len(trail) == 2 and json.loads(trail[0])["commitment"]["epoch"] == 720
