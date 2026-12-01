"""Offline stand-in for the chain (P2-T05 docker-compose smoke runs; tests).

Blocks advance with wall-clock time at ``block_s`` seconds per block, block hashes are
deterministic, the miner list is fixed, and "on-chain" writes are recorded and logged.
Implements `litmus.validator.loop.ChainView`.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable

from litmus.validator.loop import MinerInfo


class StubChain:
    def __init__(
        self,
        miners: list[MinerInfo],
        *,
        block_s: float = 1.0,
        clock: Callable[[], float] = time.time,
        log: Callable[[str], None] = print,
        owner: str | None = None,
    ) -> None:
        self._miners, self.block_s, self.clock, self.log = miners, block_s, clock, log
        self.owner = owner  # D26: weight recipient when no miner has positive skill
        self.t0 = clock()
        self.commitments: list[tuple[int, str]] = []
        self.weights: list[dict[str, float]] = []
        self.timelocked: list[tuple[int, str, float]] = []

    def block(self) -> int:
        return int((self.clock() - self.t0) / self.block_s)

    def block_hash(self, block: int) -> str:
        return "0x" + hashlib.sha256(f"stub-chain|{block}".encode()).hexdigest()

    def owner_hotkey(self) -> str | None:
        return self.owner

    def finalized_block(self) -> int:
        return self.block()

    def epoch_start_block(self) -> int:
        return self.block() + 2

    def miners(self) -> list[MinerInfo]:
        return list(self._miners)

    def publish_commitment(self, data: str) -> int:
        b = self.block()
        self.commitments.append((b, data))
        self.log(f"STUB CHAIN: commitment at block {b}: {data[:96]}...")
        return b

    def publish_timelocked(self, data: str, reveal_at_unix: float) -> int:
        """D28 stand-in: kept sealed until ``reveal_at_unix``, then listed by `revealed`."""
        b = self.block()
        self.timelocked.append((b, data, reveal_at_unix))
        self.log(f"STUB CHAIN: timelocked secret at block {b}, opens at {reveal_at_unix:.0f}")
        return b

    def revealed(self) -> list[str]:
        return [d for _, d, at in self.timelocked if self.clock() >= at]

    def set_weights(self, weights: dict[str, float]) -> None:
        self.weights.append(weights)
        self.log("STUB CHAIN: set_weights " + json.dumps(weights, sort_keys=True))
