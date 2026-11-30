"""Signed validator -> miner HTTP transport (P2-T03), implementing
`litmus.validator.loop.MinerTransport` with btauth/1 in both directions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from litmus.chain.auth import AuthFailure, sign_request, verify_response
from litmus.protocol import AuditBatch, VerdictBatch
from litmus.validator.loop import MinerInfo

ClientFactory = Callable[[MinerInfo], httpx.AsyncClient]


def _default_client(miner: MinerInfo) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=miner.endpoint or "", timeout=30.0)


class SignedMinerTransport:
    def __init__(
        self, signer: Any, self_hotkey: str, client_factory: ClientFactory = _default_client
    ) -> None:
        self.signer, self.self_hotkey, self.client_factory = signer, self_hotkey, client_factory

    async def ping(self, miner: MinerInfo) -> bool:
        """Alive and answering as the hotkey the chain says it is."""
        try:
            async with self.client_factory(miner) as c:
                r = await c.get("/health")
            return r.status_code == 200 and r.json().get("hotkey") == miner.hotkey
        except (httpx.HTTPError, ValueError):
            return False

    async def send_batch(self, miner: MinerInfo, batch: AuditBatch) -> bool:
        body = batch.model_dump_json().encode()
        headers = sign_request(
            self.signer, method="POST", path="/audit", body=body, receiver_ss58=miner.hotkey
        )
        try:
            async with self.client_factory(miner) as c:
                r = await c.post(
                    "/audit", content=body, headers={**headers, "content-type": "application/json"}
                )
            return r.status_code == 202
        except httpx.HTTPError:
            return False

    async def fetch_verdicts(self, miner: MinerInfo, epoch: int) -> VerdictBatch | None:
        path = f"/verdicts/{epoch}"
        headers = sign_request(
            self.signer, method="GET", path=path, body=b"", receiver_ss58=miner.hotkey
        )
        try:
            async with self.client_factory(miner) as c:
                r = await c.get(path, headers=headers)
        except httpx.HTTPError:
            return None
        if r.status_code != 200:
            return None
        try:
            verify_response(
                r.headers,
                r.content,
                path=path,
                self_hotkey_ss58=self.self_hotkey,
                expected_sender=miner.hotkey,
            )
            return VerdictBatch.model_validate_json(r.content)
        except (AuthFailure, ValueError):
            return None  # unsigned, forged or malformed verdicts count as missing
