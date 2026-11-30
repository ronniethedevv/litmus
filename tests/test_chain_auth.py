"""P2-T01 acceptance: unsigned / wrong receiver / tampered / replay -> 401; non-validator
caller -> 403. Dev keypairs (//Alice etc.) only; no wallet files."""

import json
import time
import types

import pytest

bt = pytest.importorskip("bittensor")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from litmus.chain.auth import (  # noqa: E402
    AuthFailure,
    CallerPolicy,
    RequestAuthenticator,
    sign_request,
)

KP = bt.sp_core.Keypair
ALICE, BOB, CHARLIE, DAVE = (
    KP.create_from_uri(u) for u in ("//Alice", "//Bob", "//Charlie", "//Dave")
)


def signer(kp):
    return types.SimpleNamespace(hotkey=kp, coldkey=kp, coldkeypub=kp)


POLICY = CallerPolicy.of(
    registered={ALICE.ss58_address, BOB.ss58_address, CHARLIE.ss58_address},
    validators={ALICE.ss58_address},
)


def app_for(miner: object) -> TestClient:
    authn = RequestAuthenticator(miner.ss58_address, POLICY)  # type: ignore[attr-defined]
    app = FastAPI()

    @app.post("/audit")
    async def audit(request: Request) -> JSONResponse:
        try:
            caller = await authn.verify_request(request, require_validator=True)
        except AuthFailure as e:
            return JSONResponse(status_code=e.status, content={"error": e.reason})
        return JSONResponse({"ok": True, "caller": caller.hotkey_ss58})

    @app.post("/peer")
    async def peer(request: Request) -> JSONResponse:
        try:
            await authn.verify_request(request, require_validator=False)
        except AuthFailure as e:
            return JSONResponse(status_code=e.status, content={"error": e.reason})
        return JSONResponse({"ok": True})

    return TestClient(app)


BODY = json.dumps({"epoch": 1, "tasks": []}).encode()


def post(client: TestClient, path: str, body: bytes, headers: dict[str, str]):
    return client.post(path, content=body, headers={**headers, "content-type": "application/json"})


def test_valid_validator_call_passes() -> None:
    c = app_for(BOB)
    h = sign_request(
        signer(ALICE), method="POST", path="/audit", body=BODY, receiver_ss58=BOB.ss58_address
    )
    r = post(c, "/audit", BODY, h)
    assert r.status_code == 200 and r.json()["caller"] == ALICE.ss58_address


def test_unsigned_wrong_receiver_tampered_replay_stale_are_401() -> None:
    c = app_for(BOB)
    assert post(c, "/audit", BODY, {}).status_code == 401  # unsigned
    h = sign_request(
        signer(ALICE), method="POST", path="/audit", body=BODY, receiver_ss58=CHARLIE.ss58_address
    )
    assert post(c, "/audit", BODY, h).status_code == 401  # signed for someone else
    h = sign_request(
        signer(ALICE), method="POST", path="/audit", body=BODY, receiver_ss58=BOB.ss58_address
    )
    assert post(c, "/audit", BODY.replace(b"1", b"2"), h).status_code == 401  # tampered
    assert post(c, "/audit", BODY, h).status_code == 200
    assert post(c, "/audit", BODY, h).status_code == 401  # replay of the same request
    old = sign_request(
        signer(ALICE),
        method="POST",
        path="/audit",
        body=BODY,
        receiver_ss58=BOB.ss58_address,
        nonce_ns=time.time_ns() - 120 * 10**9,
    )
    assert post(c, "/audit", BODY, old).status_code == 401  # stale
    other_path = sign_request(
        signer(ALICE), method="POST", path="/peer", body=BODY, receiver_ss58=BOB.ss58_address
    )
    assert post(c, "/audit", BODY, other_path).status_code == 401  # signed for another route


def test_non_validator_and_unregistered_are_403() -> None:
    c = app_for(BOB)
    h = sign_request(
        signer(CHARLIE), method="POST", path="/audit", body=BODY, receiver_ss58=BOB.ss58_address
    )
    assert post(c, "/audit", BODY, h).status_code == 403  # registered, no permit
    h = sign_request(
        signer(CHARLIE), method="POST", path="/peer", body=BODY, receiver_ss58=BOB.ss58_address
    )
    assert post(c, "/peer", BODY, h).status_code == 200  # fine where no permit is needed
    h = sign_request(
        signer(DAVE), method="POST", path="/peer", body=BODY, receiver_ss58=BOB.ss58_address
    )
    assert post(c, "/peer", BODY, h).status_code == 403  # not registered at all


def test_policy_validators_must_be_registered() -> None:
    p = CallerPolicy.of(registered={"a"}, validators={"a", "b"})
    assert p.validators == frozenset({"a"})


@pytest.mark.parametrize(
    ("offset_s", "status"),
    [(-45, 200), (20, 200), (-90, 401), (45, 401)],  # max age 60 s, clock skew 30 s (M5)
)
def test_freshness_window_tolerates_real_clock_drift(offset_s: int, status: int) -> None:
    c = app_for(BOB)
    h = sign_request(
        signer(ALICE),
        method="POST",
        path="/audit",
        body=BODY,
        receiver_ss58=BOB.ss58_address,
        nonce_ns=time.time_ns() + offset_s * 10**9,
    )
    assert post(c, "/audit", BODY, h).status_code == status
