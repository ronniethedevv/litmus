"""Bittensor v11 chain access for the validator (P2-T03), implementing
`litmus.validator.loop.ChainView`. Calls checked against bittensor 11.3.7 (PROGRESS API notes).

Read path verified live on testnet (netuid 1). Write path (`publish_commitment`,
`set_weights`) needs a registered, funded testnet wallet and is exercised in Phase 3.
"""

from __future__ import annotations

import asyncio
from typing import Any

import bittensor as bt

from litmus.validator.loop import MinerInfo


class SubtensorChain:
    def __init__(
        self,
        network: str,
        netuid: int,
        wallet: Any | None = None,
        *,
        mechid: int = 0,
        channel: int = 0,
    ) -> None:
        self.network, self.netuid, self.wallet = network, netuid, wallet
        self.mechid, self.channel = mechid, channel
        self.c = bt.Subtensor(network)

    def block(self) -> int:
        return int(self.c.block)

    def block_hash(self, block: int) -> str:
        return str(self.c.block_info(block).hash)

    def epoch_start_block(self) -> int:
        """Start block of the upcoming epoch (the one this validator round audits)."""
        nxt = self.c.read("next_epoch_start_block", netuid=self.netuid)
        if nxt is None:
            raise RuntimeError("subnet tempo is 0: no epochs")
        return int(nxt)

    def miners(self) -> list[MinerInfo]:
        async def fetch() -> Any:
            async with bt.Subtensor(self.network) as ac:
                return await bt.metagraph.fetch(ac, self.netuid, commitments=False)

        mg = asyncio.run(fetch()) if not _in_loop() else _run_in_thread(fetch)
        out = []
        for n in mg.neurons:
            ep = f"http://{n.axon}" if n.axon else None
            out.append(MinerInfo(uid=int(n.uid), hotkey=str(n.hotkey), endpoint=ep))
        return out

    def validator_permits(self) -> set[str]:
        return {n.hotkey for n in self.c.read("neurons", netuid=self.netuid) if n.validator_permit}

    def publish_commitment(self, data: str) -> int:
        if self.wallet is None:
            raise RuntimeError("publishing a commitment needs a wallet")
        self.c.execute(
            bt.SetChannelCommitment(
                netuid=self.netuid, mechid=self.mechid, channel=self.channel, data=data
            ),
            self.wallet,
        )
        got = self.c.read(
            "channel_commitment",
            netuid=self.netuid,
            mechid=self.mechid,
            channel=self.channel,
            hotkey_ss58=self.wallet.hotkey.ss58_address,
        )
        block = getattr(got, "block", None)
        return int(block) if block is not None else self.block()

    def set_weights(self, weights: dict[str, float]) -> None:
        if self.wallet is None:
            raise RuntimeError("setting weights needs a wallet")
        uid_of = {n.hotkey: int(n.uid) for n in self.c.read("neurons", netuid=self.netuid)}
        pairs = [(uid_of[h], w) for h, w in weights.items() if h in uid_of and w > 0]
        uids, ws = [u for u, _ in pairs], [w for _, w in pairs]
        intent = bt.SetWeights(netuid=self.netuid, uids=uids, weights=ws)
        self.c.execute(intent, self.wallet)


def _in_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _run_in_thread(make_coro: Any) -> Any:
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(lambda: asyncio.run(make_coro())).result()
