"""Signer loading for the entry points. ``//Name`` is a public dev key (stub chain and
localnet only); otherwise ``wallet_name/hotkey`` loads a bt.Wallet from ~/.bittensor
(testnet wallets only, CLAUDE.md rule 4)."""

from __future__ import annotations

import types
from typing import Any


def load_signer(spec: str) -> tuple[Any, str]:
    import bittensor as bt

    if spec.startswith("//"):
        kp = bt.sp_core.Keypair.create_from_uri(spec)
        return types.SimpleNamespace(hotkey=kp, coldkey=kp, coldkeypub=kp), kp.ss58_address
    name, _, hotkey = spec.partition("/")
    w = bt.Wallet(name, hotkey or "default")
    return w, w.hotkey.ss58_address
