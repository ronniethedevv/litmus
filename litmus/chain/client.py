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

    def _metagraph(self) -> Any:
        async def fetch() -> Any:
            async with bt.Subtensor(self.network) as ac:
                return await bt.metagraph.fetch(ac, self.netuid, commitments=False)

        return asyncio.run(fetch()) if not _in_loop() else _run_in_thread(fetch)

    def miners(self) -> list[MinerInfo]:
        mg = self._metagraph()
        out = []
        for n in mg.neurons:
            ep = f"http://{n.axon}" if n.axon else None
            out.append(MinerInfo(uid=int(n.uid), hotkey=str(n.hotkey), endpoint=ep))
        return out

    def validator_permits(self) -> set[str]:
        return {n.hotkey for n in self.c.read("neurons", netuid=self.netuid) if n.validator_permit}

    def owner_hotkey(self) -> str | None:
        """D26: the subnet owner's hotkey (the typed metagraph's ``owner_hotkey``)."""
        hk = getattr(self._metagraph(), "owner_hotkey", None)
        return str(hk) if hk else None

    def finalized_block(self) -> int:
        return int(self.c.finalized_block)

    def publish_commitment(self, data: str) -> int:
        """Publish and return the inclusion block. Fails loudly (Gate 2 C2): the extrinsic
        must succeed and the commitment read back from the chain must equal ``data``."""
        if self.wallet is None:
            raise RuntimeError("publishing a commitment needs a wallet")
        intent = bt.SetChannelCommitment(
            netuid=self.netuid, mechid=self.mechid, channel=self.channel, data=data
        )
        res = self.c.execute(intent, self.wallet)
        if not getattr(res, "success", False):
            raise RuntimeError(f"commitment extrinsic failed: {getattr(res, 'message', res)}")
        got = self.c.read(
            "channel_commitment",
            netuid=self.netuid,
            mechid=self.mechid,
            channel=self.channel,
            hotkey_ss58=self.wallet.hotkey.ss58_address,
        )
        if got is None or str(getattr(got, "data", got)) != data:
            raise RuntimeError("commitment read back from the chain doesn't match what was sent")
        ext = getattr(res, "extrinsic_id", None)
        if ext:
            return int(str(ext).split("-")[0])
        block = getattr(got, "block", None)
        if block is None:
            raise RuntimeError("can't determine the commitment's inclusion block")
        return int(block)

    def publish_timelocked(self, data: str, reveal_at_unix: float) -> int:
        """D28: the epoch secret as a drand-timelocked channel commitment (channel + 1). The
        chain decrypts it by itself at the drand round for ``reveal_at_unix``, so the reveal
        can't be withheld. Signed by the coldkey, like the plain commitment."""
        if self.wallet is None:
            raise RuntimeError("publishing a commitment needs a wallet")
        from bittensor import timelock

        intent = bt.SetChannelCommitment(
            netuid=self.netuid,
            mechid=self.mechid,
            channel=self.channel + 1,
            data=data,
            reveal_round=timelock.round_at(reveal_at_unix),
        )
        res = self.c.execute(intent, self.wallet)
        if not getattr(res, "success", False):
            raise RuntimeError(f"timelocked commitment failed: {getattr(res, 'message', res)}")
        got = self.c.read(
            "channel_commitment",
            netuid=self.netuid,
            mechid=self.mechid,
            channel=self.channel + 1,
            hotkey_ss58=self.wallet.hotkey.ss58_address,
        )
        if got is None:
            raise RuntimeError("timelocked commitment not found on chain after inclusion")
        ext = getattr(res, "extrinsic_id", None)
        if ext:
            return int(str(ext).split("-")[0])
        return int(got.block)

    def revealed_secrets(self, hotkey_ss58: str) -> list[str]:
        """Payloads the chain has already opened for this validator (newest last)."""
        got = self.c.read(
            "channel_commitment",
            netuid=self.netuid,
            mechid=self.mechid,
            channel=self.channel + 1,
            hotkey_ss58=hotkey_ss58,
        )
        return [str(r["data"]) for r in (getattr(got, "revealed", None) or [])]

    def set_weights(self, weights: dict[str, float]) -> None:
        if self.wallet is None:
            raise RuntimeError("setting weights needs a wallet")
        uid_of = {n.hotkey: int(n.uid) for n in self.c.read("neurons", netuid=self.netuid)}
        pairs = [(uid_of[h], w) for h, w in weights.items() if h in uid_of and w > 0]
        if not pairs:
            return  # Gate 2 M8: nothing to set (no responsive miners)
        hp = self.c.read("subnet_hyperparameters", netuid=self.netuid) or {}
        version = int(hp.get("weights_version", 0) or 0)
        intent = bt.SetWeights(
            netuid=self.netuid,
            uids=[u for u, _ in pairs],
            weights=[w for _, w in pairs],
            version_key=version,
        )
        res = self.c.execute(intent, self.wallet)
        if not getattr(res, "success", False):
            raise RuntimeError(f"set_weights failed: {getattr(res, 'message', res)}")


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
