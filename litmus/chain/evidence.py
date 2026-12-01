"""One-command epoch verification against the chain (miners, judges, anyone).

Everything the validator claims is cross-checked with chain state, never taken on trust:
- the commitment the gateway serves must equal the one on chain just before the epoch's
  randomness block (read at that historical block), and it must have landed before it;
- the randomness block hash comes from the chain;
- the reveal must open the commitment and re-derive the whole schedule (verify_reveal);
- D28: if the validator timelocked its secret, the chain's own reveal must open H_seed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from litmus.config import LitmusConfig
from litmus.protocol import Commitment, Reveal, VerdictBatch
from litmus.validator.verify import (
    VerifyReport,
    own_skill,
    receipt_ok,
    timelocked_secret_ok,
    verify_reveal,
)

HttpGet = Callable[[str], tuple[int, str]]  # url -> (status, body)


@dataclass
class Evidence:
    report: VerifyReport
    commitment: Commitment | None = None
    reveal: Reveal | None = None
    own_skill: float | None = None


def verify_epoch(
    client: Any,
    http_get: HttpGet,
    *,
    netuid: int,
    validator_hotkey: str,
    epoch: int,
    gateway: str,
    cfg: LitmusConfig,
    my_hotkey: str | None = None,
    my_verdicts: dict[str, float] | None = None,
    my_batch: VerdictBatch | None = None,
    mechid: int = 0,
    channel: int = 0,
) -> Evidence:
    rep = VerifyReport()
    ev = Evidence(rep)
    st, body = http_get(f"{gateway}/epochs/{epoch}/commitment")
    if st != 200:
        rep.checks["commitment_published"] = False
        rep.notes.append(f"gateway has no commitment for epoch {epoch} (HTTP {st})")
        return ev
    c = Commitment.model_validate_json(body)
    ev.commitment = c
    rep.checks["commitment_published"] = True
    # chain state just before the randomness block: this epoch's commitment must be active
    on_chain = client.at(c.randomness_block - 1).read(
        "channel_commitment",
        netuid=netuid,
        mechid=mechid,
        channel=channel,
        hotkey_ss58=validator_hotkey,
    )
    chain_c = None
    if on_chain is not None:
        try:
            chain_c = Commitment.model_validate_json(str(on_chain.data))
        except ValueError:
            chain_c = None
    rep.checks["commitment_on_chain"] = chain_c == c
    if chain_c != c:
        rep.notes.append("the gateway's commitment is not what the chain held for this epoch")
    inclusion = int(on_chain.block) if on_chain is not None else None
    st, body = http_get(f"{gateway}/epochs/{epoch}/reveal")
    if st != 200:
        rep.checks["revealed"] = False
        rep.notes.append("no reveal yet (it is published after the epoch's audits close)")
        return ev
    r = Reveal.model_validate_json(body)
    ev.reveal = r
    block_hash = str(client.block_info(c.randomness_block).hash)
    sub = verify_reveal(
        c,
        r,
        chain_block_hash=block_hash,
        cfg=cfg,
        epoch_start_block=c.epoch,  # epoch ids are chain epoch start blocks (Gate 2 C1)
        commit_inclusion_block=inclusion,
    )
    rep.checks.update(sub.checks)
    rep.notes.extend(sub.notes)
    tl = client.read(
        "channel_commitment",
        netuid=netuid,
        mechid=mechid,
        channel=channel + 1,
        hotkey_ss58=validator_hotkey,
    )
    payloads = [str(x["data"]) for x in (getattr(tl, "revealed", None) or [])]
    mine = [p for p in payloads if _epoch_of(p) == epoch]
    if mine:
        rep.checks["timelock_reveal"] = any(timelocked_secret_ok(c, p) for p in mine)
    else:
        rep.notes.append(
            "no chain-opened timelock secret for this epoch (D28 off, or not open yet)"
        )
    if my_batch is not None:
        rep.checks["receipt"] = receipt_ok(r, my_batch)
    if my_hotkey and my_verdicts is not None:
        ev.own_skill = own_skill(r, my_hotkey, my_verdicts, cfg)
    return ev


def _epoch_of(payload: str) -> int | None:
    try:
        return int(json.loads(payload)["epoch"])
    except (ValueError, KeyError, TypeError):
        return None
