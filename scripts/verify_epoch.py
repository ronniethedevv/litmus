"""Verify one validator epoch end to end with a single command (chain + gateway).

  python scripts/verify_epoch.py --netuid N --validator 5F... --epoch E
      [--gateway http://IP:8100] [--hotkey 5G... --verdicts my_verdicts.json]
      [--verdict-batch my_batch.json] [--network test]

The gateway defaults to the validator's published address on the metagraph. Every claim is
checked against chain state (see litmus/chain/evidence.py). Exit code 0 only if all checks pass.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import bittensor as bt
import httpx

from litmus.chain.evidence import verify_epoch
from litmus.config import LitmusConfig
from litmus.protocol import VerdictBatch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--netuid", type=int, required=True)
    ap.add_argument("--validator", required=True, help="validator hotkey (ss58)")
    ap.add_argument("--epoch", type=int, required=True, help="epoch id = its start block")
    ap.add_argument("--gateway", default=None)
    ap.add_argument("--network", default="test")
    ap.add_argument("--hotkey")
    ap.add_argument("--verdicts", help="JSON {token: p_substituted} you submitted")
    ap.add_argument("--verdict-batch", help="the signed VerdictBatch JSON you delivered")
    a = ap.parse_args()
    client = bt.Subtensor(a.network)
    gateway = a.gateway
    if gateway is None:

        async def fetch():
            async with bt.Subtensor(a.network) as ac:
                return await bt.metagraph.fetch(ac, a.netuid, commitments=False)

        mg = asyncio.run(fetch())
        axon = next((n.axon for n in mg.neurons if str(n.hotkey) == a.validator), None)
        if not axon:
            print("the validator has no published address; pass --gateway")
            return 2
        gateway = f"http://{axon}"

    def http_get(url: str) -> tuple[int, str]:
        try:
            r = httpx.get(url, timeout=20.0)
            return r.status_code, r.text
        except httpx.HTTPError as e:
            return 0, str(e)

    ev = verify_epoch(
        client,
        http_get,
        netuid=a.netuid,
        validator_hotkey=a.validator,
        epoch=a.epoch,
        gateway=gateway,
        cfg=LitmusConfig(),
        my_hotkey=a.hotkey,
        my_verdicts=json.loads(Path(a.verdicts).read_text()) if a.verdicts else None,
        my_batch=VerdictBatch.model_validate_json(Path(a.verdict_batch).read_text())
        if a.verdict_batch
        else None,
    )
    print(f"epoch {a.epoch}, validator {a.validator[:10]}…, gateway {gateway}")
    for name, ok in ev.report.checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    for n in ev.report.notes:
        print(f"NOTE  {n}")
    if a.hotkey and a.verdicts and ev.reveal is not None:
        s = ev.own_skill
        print("not audited this epoch" if s is None else f"your raw skill this epoch: {s:+.4f}")
    return 0 if ev.report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
