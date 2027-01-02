"""chain_setup funding: budget only for the hotkeys still to register, never drain the owner."""

from __future__ import annotations

import importlib.util
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(monkeypatch, balances: dict[str, float], burn: float):
    spec = importlib.util.spec_from_file_location(
        "chain_setup_fund_under_test", ROOT / "scripts" / "deploy" / "chain_setup.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class C:
        def read(self, name, **kw):
            v = burn if name == "burn" else balances[kw["coldkey_ss58"]]
            return types.SimpleNamespace(tao=v)

    def wallet(hk):
        addr = "owner" if hk in ("default", "validator") else "miners"
        return types.SimpleNamespace(coldkeypub=types.SimpleNamespace(ss58_address=addr))

    sent: list[tuple] = []
    monkeypatch.setattr(mod, "client", lambda: C())
    monkeypatch.setattr(mod, "wallet", wallet)
    monkeypatch.setattr(mod, "netuid", lambda: 843)
    monkeypatch.setattr(mod, "NETUID_FILE", ROOT / "pyproject.toml")  # any file that exists
    monkeypatch.setattr(mod, "role", lambda: "all")
    monkeypatch.setattr(mod, "btcli", lambda *a, **k: sent.append(a))
    return mod, sent


def test_budget_counts_only_what_is_left():
    import math

    mod, _ = load(__import__("pytest").MonkeyPatch(), {}, 1.0)
    assert mod.registration_budget(2.0, 0) == 0.0
    assert math.isclose(mod.registration_budget(2.0, 1), 2.0 + mod.FEE_MARGIN)
    assert mod.registration_budget(2.0, 2) > 2 * 2.0  # the burn rises after each one


def test_one_miner_left_sends_only_the_shortfall(monkeypatch):
    mod, sent = load(monkeypatch, {"miners": 2.2, "owner": 1.9}, burn=2.44)
    mod.step_fund(False, 1)
    assert len(sent) == 1
    amount = float(sent[0][sent[0].index("--amount-tao") + 1])
    assert 0.2 < amount < 0.3  # not 5 miners' worth (that drained the owner before)


def test_no_transfer_when_enough_or_owner_short(monkeypatch):
    mod, sent = load(monkeypatch, {"miners": 3.0, "owner": 1.9}, burn=2.44)
    mod.step_fund(False, 1)
    assert sent == []
    mod, sent = load(monkeypatch, {"miners": 0.0, "owner": 1.0}, burn=2.44)
    mod.step_fund(False, 1)
    assert sent == []
