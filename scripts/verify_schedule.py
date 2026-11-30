"""Miner-side check of a validator's epoch (P1-T10).

  python scripts/verify_schedule.py --commitment c.json --reveal r.json \\
      --block-hash 0x... [--hotkey 5F... --verdicts my_verdicts.json]

``--block-hash`` is the hash of the commitment's randomness block, read from the chain
(e.g. with btcli or the SDK); never take it from the validator. ``--verdicts`` is a JSON
object {token: p_substituted} of what you submitted. Exit code 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from litmus.config import LitmusConfig
from litmus.protocol import Commitment, Reveal
from litmus.validator.verify import own_skill, verify_reveal


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commitment", required=True)
    ap.add_argument("--reveal", required=True)
    ap.add_argument("--block-hash", required=True)
    ap.add_argument("--hotkey")
    ap.add_argument("--verdicts")
    a = ap.parse_args()
    cfg = LitmusConfig()
    c = Commitment.model_validate_json(Path(a.commitment).read_text())
    r = Reveal.model_validate_json(Path(a.reveal).read_text())
    rep = verify_reveal(c, r, chain_block_hash=a.block_hash, cfg=cfg)
    for name, ok in rep.checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    for n in rep.notes:
        print(f"NOTE  {n}")
    if a.hotkey and a.verdicts:
        s = own_skill(r, a.hotkey, json.loads(Path(a.verdicts).read_text()), cfg)
        print("not audited this epoch" if s is None else f"your raw skill this epoch: {s:+.4f}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
