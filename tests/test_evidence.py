"""One-command verification: a genuine epoch passes; each kind of lie is caught."""

import types

import pytest

pytest.importorskip("bittensor")

from litmus.chain.evidence import verify_epoch
from litmus.config import LitmusConfig
from litmus.validator.assign import build_schedule
from litmus.validator.commit import (
    EpochSecret,
    make_commitment,
    make_reveal,
    timelock_payload,
)

CFG = LitmusConfig(_env_file=None, other_family_enabled=False)
MINERS = [f"5Miner{i:02d}" for i in range(6)]
START = 7200  # epoch id = epoch start block
SECRET = EpochSecret(seed=bytes(range(32)), salt=bytes(range(32, 64)))
VAL = "5Validator"


def _world(*, gateway_commitment=None, inclusion_offset=-2, payload=None, chain_hash="0xabc"):
    c = make_commitment(START, SECRET, START, MINERS, CFG)
    sched = build_schedule(
        epoch=START,
        seed=SECRET.seed,
        randomness_block=c.randomness_block,
        block_hash="0xabc",
        responsive_miners=MINERS,
        cfg=CFG,
    )
    r = make_reveal(START, SECRET, sched, MINERS)
    served = gateway_commitment or c

    class View:
        def __init__(self, block: int) -> None:
            self.block = block

        def read(self, name: str, **kw):
            assert name == "channel_commitment" and kw["channel"] == 0
            assert self.block == c.randomness_block - 1  # read at the right historical block
            return types.SimpleNamespace(
                data=c.model_dump_json(), block=c.randomness_block + inclusion_offset
            )

    tl = payload if payload is not None else timelock_payload(START, SECRET)
    client = types.SimpleNamespace(
        at=View,
        block_info=lambda b: types.SimpleNamespace(hash=chain_hash),
        read=lambda name, **kw: types.SimpleNamespace(revealed=[{"data": tl, "block": 1}]),
    )
    pages = {
        f"http://gw/epochs/{START}/commitment": served.model_dump_json(),
        f"http://gw/epochs/{START}/reveal": r.model_dump_json(),
    }
    return client, lambda url: (200, pages[url]) if url in pages else (404, "")


def _run(client, get):
    return verify_epoch(
        client, get, netuid=7, validator_hotkey=VAL, epoch=START, gateway="http://gw", cfg=CFG
    ).report


def test_genuine_epoch_passes_every_check() -> None:
    rep = _run(*_world())
    assert rep.ok, rep.checks
    assert {
        "commitment_on_chain",
        "committed_before_randomness",
        "randomness_block_rule",
        "derivation",
        "block_hash",
        "timelock_reveal",
    } <= set(rep.checks)


def test_gateway_serving_a_different_commitment_is_caught() -> None:
    other = make_commitment(START, EpochSecret.new(), START, MINERS, CFG)
    rep = _run(*_world(gateway_commitment=other))
    assert not rep.ok and rep.checks["commitment_on_chain"] is False


def test_late_commitment_wrong_hash_and_bad_timelock_are_caught() -> None:
    rep = _run(*_world(inclusion_offset=0))  # landed at the randomness block
    assert rep.checks["committed_before_randomness"] is False
    rep = _run(*_world(chain_hash="0xdifferent"))  # validator used another block hash
    assert rep.checks["block_hash"] is False and rep.checks["derivation"] is False
    bad = timelock_payload(START, EpochSecret.new())
    rep = _run(*_world(payload=bad))
    assert rep.checks["timelock_reveal"] is False


def test_unrevealed_epoch_is_reported_not_passed() -> None:
    client, get = _world()

    def no_reveal(url: str):
        return (404, "") if url.endswith("/reveal") else get(url)

    rep = _run(client, no_reveal)
    assert not rep.ok and rep.checks["revealed"] is False
