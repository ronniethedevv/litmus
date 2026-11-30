"""Record the testnet facts the docs rely on (Gate 0 review m8).

Read-only: no wallet, no keys. Run with the chain extra installed:
  .venv-chain/bin/python scripts/deploy/testnet_reads.py
Writes results/<date>_testnet_reads.json.
"""

from __future__ import annotations

import collections
import datetime as dt
import json
from pathlib import Path

import bittensor as bt


def main() -> None:
    c = bt.Subtensor("test")
    subs = list(c.read("subnets"))
    newest = [int(getattr(n, "netuid", n)) for n in subs[-25:]]
    tempos = collections.Counter(
        c.read("subnet_hyperparameters", netuid=n)["tempo"] for n in newest
    )
    hp1 = c.read("subnet_hyperparameters", netuid=1)
    res = {
        "date": dt.date.today().isoformat(),
        "bittensor_version": bt.__version__,
        "block": c.block,
        "block_time_s": c.read("block_time"),
        "is_fast_blocks": c.is_fast_blocks(),
        "subnet_registration_cost_tao": str(c.read("subnet_registration_cost")),
        "hotkey_burn_netuid1_tao": str(c.read("burn", netuid=1)),
        "n_subnets": len(subs),
        "tempo_counts_newest_25": {str(k): v for k, v in tempos.items()},
        "netuid1": {
            k: hp1.get(k)
            for k in (
                "tempo",
                "weights_rate_limit",
                "commit_reveal_weights_enabled",
                "commit_reveal_period",
            )
        },
    }
    out = Path("results") / f"{res['date']}_testnet_reads.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
