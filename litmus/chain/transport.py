"""Signed validator -> miner HTTP transport (P2-T03), implementing
`litmus.validator.loop.MinerTransport` with btauth/1 in both directions."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx

from litmus.chain.auth import AuthFailure, sign_request, verify_response
from litmus.protocol import AuditBatch, VerdictBatch
from litmus.validator.loop import MinerInfo

ClientFactory = Callable[[MinerInfo], httpx.AsyncClient]


def _default_client(miner: MinerInfo) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=miner.endpoint or "", timeout=30.0)


class TooLarge(Exception):
    pass


async def _bounded(
    c: httpx.AsyncClient, method: str, path: str, cap: int, **kw: Any
) -> tuple[httpx.Response, bytes]:
    """A request whose response body is read up to ``cap`` bytes (Gate 2 M4): a miner can't
    make the validator buffer an unbounded body."""
    async with c.stream(method, path, **kw) as r:
        buf = bytearray()
        async for chunk in r.aiter_bytes():
            buf += chunk
            if len(buf) > cap:
                raise TooLarge(path)
        return r, bytes(buf)


class SignedMinerTransport:
    """Every call is bounded in time (client timeout) and response size; sends are retried
    with a fresh signature (btauth/1 nonces are single-use)."""

    def __init__(
        self,
        signer: Any,
        self_hotkey: str,
        client_factory: ClientFactory = _default_client,
        *,
        max_response_bytes: int = 256 * 1024,
        send_attempts: int = 3,
        retry_wait_s: float = 2.0,
    ) -> None:
        self.signer, self.self_hotkey, self.client_factory = signer, self_hotkey, client_factory
        self.cap = max_response_bytes
        self.attempts = send_attempts
        self.retry_wait_s = retry_wait_s

    async def ping(self, miner: MinerInfo) -> bool:
        """D27: alive, and the reply is signed by the hotkey the chain lists for this
        endpoint (an unsigned or foreign-signed reply means not responsive)."""
        headers = sign_request(
            self.signer, method="GET", path="/health", body=b"", receiver_ss58=miner.hotkey
        )
        try:
            async with self.client_factory(miner) as c:
                r, body = await _bounded(c, "GET", "/health", 4096, headers=headers)
            if r.status_code != 200:
                return False
            verify_response(
                r.headers,
                body,
                path="/health",
                self_hotkey_ss58=self.self_hotkey,
                expected_sender=miner.hotkey,
            )
            return bool(json.loads(body).get("hotkey") == miner.hotkey)
        except (httpx.HTTPError, ValueError, AttributeError, TooLarge, AuthFailure):
            return False

    async def send_batch(self, miner: MinerInfo, batch: AuditBatch) -> bool:
        """True once the miner acknowledges the whole batch (202, accepted = number of tasks;
        ``started`` false just means it already had this exact batch from an earlier try)."""
        body = batch.model_dump_json().encode()
        for attempt in range(self.attempts):
            headers = sign_request(
                self.signer, method="POST", path="/audit", body=body, receiver_ss58=miner.hotkey
            )
            try:
                async with self.client_factory(miner) as c:
                    r, got = await _bounded(
                        c,
                        "POST",
                        "/audit",
                        4096,
                        content=body,
                        headers={**headers, "content-type": "application/json"},
                    )
                if r.status_code == 202:
                    ack = json.loads(got)
                    return bool(
                        ack.get("epoch") == batch.epoch and ack.get("accepted") == len(batch.tasks)
                    )
                if 400 <= r.status_code < 500:
                    return False  # rejected: retrying won't help
            except (httpx.HTTPError, ValueError, AttributeError, TooLarge):
                pass
            if attempt + 1 < self.attempts:
                await asyncio.sleep(self.retry_wait_s * (attempt + 1))
        return False

    async def fetch_verdicts(self, miner: MinerInfo, epoch: int) -> VerdictBatch | None:
        path = f"/verdicts/{epoch}"
        headers = sign_request(
            self.signer, method="GET", path=path, body=b"", receiver_ss58=miner.hotkey
        )
        try:
            async with self.client_factory(miner) as c:
                r, body = await _bounded(c, "GET", path, self.cap, headers=headers)
        except (httpx.HTTPError, TooLarge):
            return None
        if r.status_code != 200:
            return None
        try:
            verify_response(
                r.headers,
                body,
                path=path,
                self_hotkey_ss58=self.self_hotkey,
                expected_sender=miner.hotkey,
            )
            return VerdictBatch.model_validate_json(body)
        except (AuthFailure, ValueError):
            return None  # unsigned, forged or malformed verdicts count as missing
