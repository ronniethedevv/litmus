"""P4-T01: the leaderboard renders from the validator store alone."""

import json
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.report.leaderboard import load, render
from litmus.validator.commit import EpochSecret, make_commitment
from litmus.validator.store import Store


def test_leaderboard_from_store(tmp_path: Path) -> None:
    store = Store(tmp_path / "v.sqlite")
    cfg = LitmusConfig(_env_file=None)
    for e, ema in ((720, 0.05), (1080, 0.09)):
        store.save_commitment(make_commitment(e, EpochSecret.new(), e, ["H1", "L5"], cfg))
        store.save_epoch_scores(e, {"H1": 0.3}, {"H1": ema, "L5": -0.02}, {"H1": 1.0})
    store.db.execute("UPDATE epochs SET weights = ? WHERE epoch = 720", ('{"H1": 1.0}',))
    store.db.execute("UPDATE epochs SET weights = ? WHERE epoch = 1080", ('{"OWNER": 1.0}',))
    store.db.commit()
    names = tmp_path / "addresses.json"
    names.write_text(json.dumps({"coldkey": "C", "miner1": "H1", "miner5": "L5"}))
    data = load(tmp_path / "v.sqlite", names)
    assert [s["name"] for s in data["series"]] == ["miner1", "miner5"]
    assert data["series"][0]["role"] == "honest" and data["last_epoch"] == 1080
    # the weights actually set, including the D26 owner fallback (not a scored miner)
    assert data["shares"] == [{"name": "owner (no miner positive)", "weight": 1.0}]
    assert [r["revealed"] for r in data["log"]] == [False, False]
    page = render(data, "Test <board>")
    assert "Test &lt;board&gt;" in page and "__DATA__" not in page
    assert page.count("</script>") == 1  # embedded JSON can't close the script tag
