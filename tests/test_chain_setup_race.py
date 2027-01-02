"""chain_setup.race_create: submit just before the subnet slot, retry with fresh transactions,
detect the win.

Uses a fake ``bittensor`` module, so it needs no chain and no network.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER = "5OwnerHotkey"


class FakeChain:
    def __init__(self, opens: int, start: int, win_after: int = 2):
        self.block_no = start
        self.opens = opens
        self.submits: list[int] = []  # blocks at which we submitted
        self.win_after = win_after  # refusals (rate_limited) before the chain accepts
        self.owned = False
        self.payloads: list[bytes] = []  # every payload submitted, in order
        self.refused: set[bytes] = set()  # payloads the pool refused, and so now bans
        self.tips: list[int] = []

    def advance(self, seconds: float) -> None:
        self.block_no += max(1, int(seconds // 12)) if seconds >= 12 else 0
        if seconds < 12:
            self._ticks = getattr(self, "_ticks", 0) + seconds
            if self._ticks >= 12:
                self._ticks = 0
                self.block_no += 1


def fake_bt(chain: FakeChain) -> types.ModuleType:
    bt = types.ModuleType("bittensor")
    sm = types.SimpleNamespace(
        SubnetOwnerHotkey="SubnetOwnerHotkey",
        LastRateLimitedBlock="LastRateLimitedBlock",
        NetworkRateLimit="NetworkRateLimit",
    )
    bt.storage = types.SimpleNamespace(SubtensorModule=sm)

    class Wallet:
        def __init__(self, *a):
            self.coldkeypub = types.SimpleNamespace(ss58_address="5Cold")

        def get_coldkey(self, password):
            assert password == "pw"
            return types.SimpleNamespace(sign=lambda payload: b"sig:" + payload)

    class Client:
        def __init__(self, network):
            assert network == "test"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def query_map(self, item):
            return {7: OWNER} if chain.owned else {1: "5Someone"}

        async def query(self, item, params=None):
            return chain.opens - 720 if item == "LastRateLimitedBlock" else 720

        def block(self):
            return chain.block_no

        async def read(self, name, **kw):
            return types.SimpleNamespace(tao=5.0)

        async def plan(self, intent, w):
            chain.signed_at = chain.block_no
            return types.SimpleNamespace(call="register_network", signer_address="5Cold")

        async def prepare_call(self, call, *, address, tip, period):
            chain.tips.append(tip)
            return types.SimpleNamespace(payload=b"payload:%d" % tip)

        async def submit_signature(self, unsigned, sig, **kw):
            assert sig == b"sig:" + unsigned.payload
            chain.submits.append(chain.block_no)
            chain.payloads.append(unsigned.payload)
            if unsigned.payload in chain.refused:  # like a real pool: refused bytes are banned
                err = types.SimpleNamespace(code="unknown")
                return types.SimpleNamespace(
                    success=False, error=err, message="Transaction is temporarily banned"
                )
            if len(chain.submits) <= chain.win_after:
                chain.refused.add(unsigned.payload)
                err = types.SimpleNamespace(code="rate_limited")
                return types.SimpleNamespace(success=False, error=err, message="rate limited")
            chain.owned = True
            return types.SimpleNamespace(success=True, error=None, message="ok")

    bt.Wallet = Wallet
    bt.Subtensor = Client
    bt.RegisterSubnet = lambda: "register"
    bt.Policy = lambda **kw: kw
    return bt


def load_chain_setup(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "chain_setup_under_test", ROOT / "scripts" / "deploy" / "chain_setup.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pw = tmp_path / "coldkey.pw"
    pw.write_text("pw\n")
    monkeypatch.setattr(mod, "PW_FILE", pw)
    return mod


def test_race_submits_one_block_early_and_retries(tmp_path, monkeypatch):
    chain = FakeChain(opens=1000, start=900)
    monkeypatch.setitem(sys.modules, "bittensor", fake_bt(chain))
    mod = load_chain_setup(tmp_path, monkeypatch)

    async def fake_sleep(seconds):
        chain.advance(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    netuid = asyncio.run(mod.race_create(OWNER, cost=1.0, tip=0.25))
    assert netuid == 7
    assert min(chain.tips) == 250_000_000  # τ0.25 in rao
    assert len(set(chain.tips)) == len(chain.tips)  # every transaction unique
    assert chain.signed_at < chain.opens - 2  # signed ahead of time
    assert chain.submits, "never submitted"
    assert chain.opens - 2 <= chain.submits[0] < chain.opens  # sent before the slot block
    assert len(chain.submits) == 3  # two refusals, then accepted
    assert len(set(chain.payloads)) == len(chain.payloads)  # never resent refused bytes


def test_race_never_resends_refused_bytes_through_a_long_refusal(tmp_path, monkeypatch):
    """Regression for slot 8794838: after the first refusal the pool bans those exact bytes,
    so every later send must be a different transaction, including after a batch runs out."""
    chain = FakeChain(opens=1000, start=900, win_after=150)  # more refusals than one batch
    monkeypatch.setitem(sys.modules, "bittensor", fake_bt(chain))
    mod = load_chain_setup(tmp_path, monkeypatch)

    async def fake_sleep(seconds):
        chain.advance(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    assert asyncio.run(mod.race_create(OWNER, cost=1.0, tip=0.25)) == 7
    assert len(chain.submits) == 151
    assert len(set(chain.payloads)) == 151


def test_race_returns_existing_subnet_without_submitting(tmp_path, monkeypatch):
    chain = FakeChain(opens=1000, start=900)
    chain.owned = True
    monkeypatch.setitem(sys.modules, "bittensor", fake_bt(chain))
    mod = load_chain_setup(tmp_path, monkeypatch)
    assert asyncio.run(mod.race_create(OWNER, cost=1.0)) == 7
    assert chain.submits == []
