import json
import subprocess
import sys
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.protocol import AuditVerdict, EpochSchedule, Reveal, Variant, VerdictBatch
from litmus.scoring import raw_skill
from litmus.validator.assign import build_schedule
from litmus.validator.commit import (
    EpochSecret,
    make_commitment,
    make_reveal,
    randomness_block_for,
)
from litmus.validator.verify import own_skill, receipt_ok, verify_reveal

CFG = LitmusConfig(_env_file=None, other_family_enabled=False)
MINERS = [f"5Miner{i:02d}" for i in range(8)]
START, BH = 1231, "0xchainhash1234"
BLOCK = randomness_block_for(START, CFG)
SECRET = EpochSecret(seed=bytes(range(32)), salt=bytes(range(32, 64)))


def _epoch():
    c = make_commitment(3, SECRET, START, MINERS, CFG)
    s = build_schedule(
        epoch=3,
        seed=SECRET.seed,
        randomness_block=BLOCK,
        block_hash=BH,
        responsive_miners=MINERS,
        cfg=CFG,
    )
    return c, s, make_reveal(3, SECRET, s, MINERS)


def _tampered(s: EpochSchedule) -> EpochSchedule:
    d = s.model_dump()
    for e in d["entries"]:
        if e["variant"] == Variant.HONEST:  # relabel one honest decoy as substituted
            e.update(variant=Variant.QUANTIZED, lora_seed=1)
            break
    return EpochSchedule.model_validate(d)


def test_honest_reveal_passes_every_check() -> None:
    c, _, r = _epoch()
    rep = verify_reveal(c, r, chain_block_hash=BH, cfg=CFG)
    assert rep.ok and set(rep.checks) == {"h_seed", "miners", "config", "block_hash", "derivation"}


def test_tampered_schedule_fails_derivation() -> None:
    c, s, r = _epoch()
    bad = r.model_copy(update={"schedule": _tampered(s)})
    rep = verify_reveal(c, bad, chain_block_hash=BH, cfg=CFG)
    assert not rep.ok and rep.checks["derivation"] is False
    assert rep.checks["h_seed"] and rep.checks["block_hash"] and rep.checks["miners"]
    assert rep.checks["config"]


def test_wrong_seed_wrong_block_hash_and_changed_miner_set_fail() -> None:
    c, s, r = _epoch()
    other = EpochSecret(seed=bytes(32), salt=SECRET.salt)
    assert not verify_reveal(
        c, make_reveal(3, other, s, MINERS), chain_block_hash=BH, cfg=CFG
    ).checks["h_seed"]
    rep = verify_reveal(c, r, chain_block_hash="0xreal-hash-differs", cfg=CFG)
    assert not rep.checks["block_hash"] and not rep.checks["derivation"]
    grind = [*MINERS, "5DummyHotkey"]  # validator adds a hotkey after seeing the randomness
    s2 = build_schedule(
        epoch=3,
        seed=SECRET.seed,
        randomness_block=BLOCK,
        block_hash=BH,
        responsive_miners=grind,
        cfg=CFG,
    )
    rep = verify_reveal(c, make_reveal(3, SECRET, s2, grind), chain_block_hash=BH, cfg=CFG)
    assert rep.checks["miners"] is False and rep.checks["derivation"] is True
    other_cfg = LitmusConfig(_env_file=None, other_family_enabled=False, k_decoys=9)
    rep = verify_reveal(c, r, chain_block_hash=BH, cfg=other_cfg)
    assert rep.checks["config"] is False and rep.notes


def test_malformed_reveal_fails_cleanly() -> None:
    c, s, r = _epoch()
    bad = Reveal(epoch=3, seed=r.seed, salt=r.salt, schedule=s, responsive_miners=())
    rep = verify_reveal(c, bad, chain_block_hash=BH, cfg=CFG)
    assert not rep.ok


def test_own_skill_matches_scoring() -> None:
    _, s, r = _epoch()
    m = s.audited_miners[0]
    entries = s.entries_for(m)
    verdicts = {e.token: 0.8 if e.label else 0.2 for e in entries}
    expected = raw_skill(
        [int(e.label or 0) for e in entries],
        [verdicts[e.token] for e in entries],
        CFG.clip_lo,
        CFG.clip_hi,
    )
    assert own_skill(r, m, verdicts, CFG) == expected
    unaudited = next(x for x in MINERS if x not in s.audited_miners)
    assert own_skill(r, unaudited, {}, CFG) is None


def test_cli(tmp_path: Path) -> None:
    c, s, r = _epoch()
    (tmp_path / "c.json").write_text(c.model_dump_json())
    (tmp_path / "r.json").write_text(r.model_dump_json())
    (tmp_path / "t.json").write_text(
        r.model_copy(update={"schedule": _tampered(s)}).model_dump_json()
    )
    m = s.audited_miners[0]
    (tmp_path / "v.json").write_text(json.dumps({e.token: 0.7 for e in s.entries_for(m)}))

    def run(rev: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "scripts/verify_schedule.py",
                "--commitment",
                str(tmp_path / "c.json"),
                "--reveal",
                str(tmp_path / rev),
                "--block-hash",
                BH,
                "--hotkey",
                m,
                "--verdicts",
                str(tmp_path / "v.json"),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env={"PATH": "/usr/bin", "LITMUS_OTHER_FAMILY_ENABLED": "false"},
        )

    ok = run("r.json")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "PASS  derivation" in ok.stdout and "your raw skill" in ok.stdout
    bad = run("t.json")
    assert bad.returncode == 1 and "FAIL  derivation" in bad.stdout


def test_config_hash_ignores_deployment_fields_only() -> None:
    a = LitmusConfig(_env_file=None).mechanism_hash()
    assert a == LitmusConfig(_env_file=None, netuid=42, wallet_name="x").mechanism_hash()
    assert a != LitmusConfig(_env_file=None, budget_b=31).mechanism_hash()
    assert a != LitmusConfig(_env_file=None, t_min=0.8).mechanism_hash()


def test_d24_randomness_rule_inclusion_and_receipts() -> None:
    c, s, _ = _epoch()
    assert c.randomness_block == START + CFG.commit_delta_blocks
    m = s.audited_miners[0]
    batch = VerdictBatch(
        epoch=3,
        miner_hotkey=m,
        verdicts=tuple(
            AuditVerdict(token=e.token, p_substituted=0.7, n_queries=30) for e in s.entries_for(m)
        ),
    )
    r = make_reveal(3, SECRET, s, MINERS, verdicts=[batch])
    ok = verify_reveal(
        c,
        r,
        chain_block_hash=BH,
        cfg=CFG,
        epoch_start_block=START,
        commit_inclusion_block=START + 1,
    )
    assert ok.ok and ok.checks["randomness_block_rule"] and ok.checks["committed_before_randomness"]
    late = verify_reveal(c, r, chain_block_hash=BH, cfg=CFG, commit_inclusion_block=BLOCK + 5)
    assert not late.checks["committed_before_randomness"]  # posted after the randomness existed
    moved = c.model_copy(update={"randomness_block": BLOCK + 7})  # validator-chosen block
    assert not verify_reveal(
        moved, r, chain_block_hash=BH, cfg=CFG, epoch_start_block=START
    ).checks["randomness_block_rule"]
    assert receipt_ok(r, batch)
    altered = batch.model_copy(update={"verdicts": batch.verdicts[1:]})  # one verdict dropped
    assert not receipt_ok(r, altered)
    assert not receipt_ok(make_reveal(3, SECRET, s, MINERS), batch)  # no receipt at all
