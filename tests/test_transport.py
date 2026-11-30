"""Gate 2 M4: the validator's miner transport bounds responses and retries sends."""

import types

import pytest

bt = pytest.importorskip("bittensor")

import httpx  # noqa: E402

from litmus.chain.transport import SignedMinerTransport  # noqa: E402
from litmus.protocol import AuditBatch, AuditTask  # noqa: E402
from litmus.validator.loop import MinerInfo  # noqa: E402

KP = bt.sp_core.Keypair
ALICE, BOB = KP.create_from_uri("//Alice"), KP.create_from_uri("//Bob")
MINER = MinerInfo(uid=1, hotkey=BOB.ss58_address, endpoint="http://bob")
BATCH = AuditBatch(
    epoch=3,
    h_seed="0" * 64,
    deadline_unix=2e9,
    tasks=(
        AuditTask(
            token="t" * 20,
            endpoint_url="http://gw/e/x/v1",
            claimed_model="m",
            budget_b=4,
            max_tokens=8,
        ),
    ),
)


def _transport(handler) -> SignedMinerTransport:
    signer = types.SimpleNamespace(hotkey=ALICE, coldkey=ALICE, coldkeypub=ALICE)
    return SignedMinerTransport(
        signer,
        ALICE.ss58_address,
        lambda m: httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://bob"),
        max_response_bytes=1000,
        retry_wait_s=0.0,
    )


async def test_send_retries_server_errors_with_fresh_signatures() -> None:
    nonces: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        nonces.append(req.headers[bt.http_auth.HEADER_NONCE])
        if len(nonces) < 3:
            return httpx.Response(503)
        return httpx.Response(202, json={"epoch": 3, "accepted": 1, "started": True})

    assert await _transport(handler).send_batch(MINER, BATCH) is True
    assert len(set(nonces)) == 3


async def test_send_rejection_and_partial_ack_are_not_sent() -> None:
    calls = []

    def rejected(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(422, json={"error": "x"})

    assert await _transport(rejected).send_batch(MINER, BATCH) is False
    assert len(calls) == 1  # no retry on a 4xx

    def partial(req: httpx.Request) -> httpx.Response:
        return httpx.Response(202, json={"epoch": 3, "accepted": 0, "started": True})

    assert await _transport(partial).send_batch(MINER, BATCH) is False


async def test_oversized_responses_are_dropped() -> None:
    def huge(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000)

    t = _transport(huge)
    assert await t.fetch_verdicts(MINER, 3) is None
    assert await t.ping(MINER) is False


async def test_ping_requires_a_reply_signed_by_the_miner() -> None:
    from litmus.chain.auth import sign_response

    def reply(kp):
        def handler(req: httpx.Request) -> httpx.Response:
            body = f'{{"hotkey":"{BOB.ss58_address}"}}'.encode()
            h = (
                sign_response(
                    types.SimpleNamespace(hotkey=kp, coldkey=kp, coldkeypub=kp),
                    path="/health",
                    body=body,
                    receiver_ss58=ALICE.ss58_address,
                )
                if kp
                else {}
            )
            return httpx.Response(200, content=body, headers=h)

        return handler

    assert await _transport(reply(BOB)).ping(MINER) is True
    assert await _transport(reply(None)).ping(MINER) is False  # unsigned claim
    eve = KP.create_from_uri("//Eve")
    assert await _transport(reply(eve)).ping(MINER) is False  # someone else's server
