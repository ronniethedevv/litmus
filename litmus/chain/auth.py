"""btauth/1 request signing and verification with a metagraph-based caller policy (P2-T01).

Wraps `bt.http_auth.sign` / `bt.http_auth.verify` (signatures verified against the installed
bittensor 11.3.7; PROGRESS.md API notes):
- any authentication failure (malformed headers, wrong receiver, stale, bad signature, replay)
  -> 401, and the endpoint does no work (fail closed)
- authenticated but not allowed (unregistered, or no validator permit where one is required)
  -> 403
The body is verified exactly as received (raw bytes, before parsing), and the path includes
the query string, as btauth/1 requires.
"""

from __future__ import annotations

import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

import bittensor as bt
from fastapi import Request


class AuthFailure(Exception):
    def __init__(self, status: int, reason: str) -> None:
        super().__init__(f"{status}: {reason}")
        self.status = status
        self.reason = reason


@dataclass(frozen=True)
class CallerPolicy:
    """Who may call: hotkeys registered on the subnet, and the subset with a validator
    permit (for validator-only routes such as the miner's /audit)."""

    registered: frozenset[str]
    validators: frozenset[str]

    @classmethod
    def of(cls, registered: Collection[str], validators: Collection[str]) -> CallerPolicy:
        reg = frozenset(registered)
        return cls(registered=reg, validators=frozenset(validators) & reg)

    def check(self, hotkey: str, *, require_validator: bool) -> None:
        if hotkey not in self.registered:
            raise AuthFailure(403, "caller is not registered on the subnet")
        if require_validator and hotkey not in self.validators:
            raise AuthFailure(403, "caller has no validator permit")


class RequestAuthenticator:
    """Server side: verify btauth/1 headers, block replays, apply the caller policy."""

    def __init__(
        self,
        self_hotkey_ss58: str,
        policy: CallerPolicy,
        *,
        max_age_s: float = 60.0,
        allowed_skew_s: float = 30.0,
    ) -> None:
        """Freshness defaults tolerate real hosts' clock drift (Gate 2 M5); replays inside the
        window are still blocked by the nonce store, kept for 2x max_age (>= 90 s)."""
        self.self_hotkey = self_hotkey_ss58
        self.policy = policy
        self.max_age = max_age_s
        self.skew = allowed_skew_s
        self.nonces = bt.http_auth.InMemoryNonceStore(retention=max(90.0, 2 * max_age_s))

    def update_policy(self, policy: CallerPolicy) -> None:
        self.policy = policy

    def verify(
        self,
        headers: Mapping[str, str],
        body: bytes,
        *,
        method: str,
        path: str,
        require_validator: bool,
        now_ns: int | None = None,
    ) -> Any:
        try:
            caller = bt.http_auth.verify(
                headers,
                body,
                method=method,
                path=path,
                self_hotkey_ss58=self.self_hotkey,
                expected_crypto_type=bt.CRYPTO_SR25519,
                max_age=self.max_age,
                allowed_skew=self.skew,
                require_receiver=True,
                nonce_store=self.nonces,
                now_ns=now_ns,
            )
        except bt.http_auth.AuthError as e:
            raise AuthFailure(401, type(e).__name__) from None
        self.policy.check(caller.hotkey_ss58, require_validator=require_validator)
        return caller

    async def verify_request(self, request: Request, *, require_validator: bool) -> Any:
        """For FastAPI handlers: reads the raw body and the exact request target.

        The claimed hotkey is checked against the policy first, so unregistered callers cost
        no body read, signature check or nonce-store entry (Gate 2 M3); after verification the
        policy is applied again to the authenticated hotkey."""
        claimed = request.headers.get(bt.http_auth.HEADER_HOTKEY)
        if claimed is None:
            raise AuthFailure(401, "MalformedAuth")
        self.policy.check(claimed, require_validator=require_validator)
        body = await request.body()
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return self.verify(
            request.headers,
            body,
            method=request.method,
            path=target,
            require_validator=require_validator,
        )


def sign_request(
    signer: Any,
    *,
    method: str,
    path: str,
    body: bytes,
    receiver_ss58: str,
    nonce_ns: int | None = None,
) -> dict[str, str]:
    """Client side: btauth/1 headers for one request. ``signer`` is a `bt.Wallet` or any
    object with a ``hotkey`` keypair. Every retry must sign again (fresh nonce)."""
    headers: dict[str, str] = bt.http_auth.sign(
        signer,
        method=method,
        path=path,
        body=body,
        receiver_ss58=receiver_ss58,
        nonce_ns=nonce_ns if nonce_ns is not None else time.time_ns(),
    )
    return headers


def sign_response(signer: Any, *, path: str, body: bytes, receiver_ss58: str) -> dict[str, str]:
    """Miner side: sign a response body for the validator that asked (method "RESPONSE"),
    so verdicts can't be forged or altered in transit."""
    return sign_request(
        signer, method="RESPONSE", path=path, body=body, receiver_ss58=receiver_ss58
    )


def verify_response(
    headers: Mapping[str, str],
    body: bytes,
    *,
    path: str,
    self_hotkey_ss58: str,
    expected_sender: str,
    nonces: Any | None = None,
) -> None:
    """Validator side: the response must be signed by ``expected_sender`` for us."""
    try:
        caller = bt.http_auth.verify(
            headers,
            body,
            method="RESPONSE",
            path=path,
            self_hotkey_ss58=self_hotkey_ss58,
            expected_crypto_type=bt.CRYPTO_SR25519,
            require_receiver=True,
            nonce_store=nonces or bt.http_auth.InMemoryNonceStore(),
        )
    except bt.http_auth.AuthError as e:
        raise AuthFailure(401, type(e).__name__) from None
    if caller.hotkey_ss58 != expected_sender:
        raise AuthFailure(401, "response signed by an unexpected hotkey")


def fastapi_authenticator(authn: RequestAuthenticator) -> Any:
    """Adapter for litmus.miner.server: async (request, require_validator) -> caller hotkey."""

    async def authenticate(request: Request, require_validator: bool) -> str:
        caller = await authn.verify_request(request, require_validator=require_validator)
        return str(caller.hotkey_ss58)

    return authenticate
