"""Append one metagraph snapshot to ~/.litmus/metagraph.jsonl (P3-T04). Read-only.

Run every 30 minutes by litmus-snapshot.timer (scripts/deploy/services.sh). The metagraph only
shows the current state, so this builds the incentive / emission history for the export.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path

import bittensor as bt

L = Path.home() / ".litmus"


def main() -> None:
    netuid = int((L / "netuid").read_text().strip())

    async def fetch():
        async with bt.Subtensor("test") as ac:
            return await bt.metagraph.fetch(ac, netuid, commitments=False)

    mg = asyncio.run(fetch())
    row = {
        "time_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "block": int(mg.block),
        "netuid": netuid,
        "owner_hotkey": str(mg.owner_hotkey),
        "neurons": [
            {
                "uid": int(n.uid),
                "hotkey": str(n.hotkey),
                "incentive": float(n.incentive),
                "emission_alpha": float(n.emission.alpha),
                "dividends": float(n.dividends),
                "validator_permit": bool(n.validator_permit),
                "axon": n.axon,
                "last_update": int(n.last_update),
            }
            for n in mg.neurons
        ],
    }
    with (L / "metagraph.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")
    print(f"snapshot at block {row['block']}: {len(row['neurons'])} neurons")


if __name__ == "__main__":
    main()
