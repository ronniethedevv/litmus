"""Opaque per-miner endpoints with budgets (docs/02 §3; D9; Gate 0 review M3).

``POST /e/{token}/v1/chat/completions`` and ``/e/{token}/v1/completions``:
1. unknown token -> 404 (same body as every other 404)
2. request validation; prompt longer than ``max_prompt_tokens`` -> 413
3. budget: each request costs ``n`` (so ``n`` can't bypass B); over budget -> 429
4. D9: temperature clamped up to ``t_min``; any client ``seed`` replaced by a secret one;
   ``max_tokens`` clamped to the cap
5. per-miner fair queuing: at most ``max_inflight_per_miner`` concurrent requests per miner
6. forward to the decoy farm or the real upstream; rebuild the response (normalize.py)
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from litmus.gateway.normalize import TokenCounter, error_response, normalise, prompt_text
from litmus.protocol import Commitment, Reveal


def mint_token() -> str:
    """Opaque, unlinkable endpoint token (192 random bits, URL-safe)."""
    return secrets.token_urlsafe(24)


@dataclass(frozen=True)
class Upstream:
    """Where an opaque token really goes. Never shown to miners."""

    kind: Literal["decoy", "real"]
    key: str  # decoy farm token, or the real endpoint's base URL (…/v1)
    real_model: str | None = None  # model name to send to a real upstream
    api_key_env: str | None = None  # env var holding the real upstream's key
    extra_body: dict[str, Any] | None = field(default=None, hash=False)  # e.g. provider pin


@dataclass
class Route:
    miner_hotkey: str
    upstream: Upstream
    budget: int
    used: int = 0


@dataclass
class GatewayConfig:
    claimed_model: str
    t_min: float
    max_tokens_cap: int
    max_prompt_tokens: int
    max_inflight_per_miner: int = 1
    upstream_timeout_s: float = 120.0


@dataclass
class Gateway:
    cfg: GatewayConfig
    count_tokens: TokenCounter
    decoy_client: httpx.AsyncClient
    real_client: httpx.AsyncClient
    routes: dict[str, Route] = field(default_factory=dict)
    _sems: dict[str, asyncio.Semaphore] = field(default_factory=dict)

    def load_epoch(self, routes: dict[str, Route]) -> None:
        self.routes = dict(routes)
        self._sems = {}

    def queries_used(self, token: str) -> int:
        return self.routes[token].used

    def _sem(self, miner: str) -> asyncio.Semaphore:
        if miner not in self._sems:
            self._sems[miner] = asyncio.Semaphore(self.cfg.max_inflight_per_miner)
        return self._sems[miner]

    def _rewrite(self, body: dict[str, Any]) -> dict[str, Any]:
        """Whitelist only. Every other sampling control (top_p, top_k, min_p, logit_bias,
        penalties, stop, ...) is dropped and top_p is forced to 1, so the T_min floor can't
        be bypassed into near-greedy decoding (D9; Gate 1 review C1)."""
        out: dict[str, Any] = {}
        if "messages" in body:
            out["messages"] = [
                {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
                for m in body["messages"]
            ]
        else:
            out["prompt"] = str(body.get("prompt", ""))
        if "model" in body:
            out["model"] = body["model"]
        out["n"] = int(body.get("n", 1))
        out["temperature"] = max(float(body.get("temperature", 1.0)), self.cfg.t_min)
        out["top_p"] = 1.0
        out["seed"] = secrets.randbits(31)
        mt = body.get("max_tokens")
        out["max_tokens"] = min(int(mt), self.cfg.max_tokens_cap) if mt else self.cfg.max_tokens_cap
        return out

    async def _forward(self, route: Route, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        path = "chat/completions" if kind == "chat" else "completions"
        up = route.upstream
        if up.kind == "decoy":
            r = await self.decoy_client.post(f"/decoy/{up.key}/v1/{path}", json=body)
        else:
            headers = {}
            if up.api_key_env:
                headers["Authorization"] = f"Bearer {os.environ.get(up.api_key_env, '')}"
            r = await self.real_client.post(
                f"{up.key.rstrip('/')}/{path}",
                json={**body, **(up.extra_body or {}), "model": up.real_model or body.get("model")},
                headers=headers,
            )
        r.raise_for_status()
        result: dict[str, Any] = r.json()
        return result

    async def handle(self, token: str, kind: str, request: Request) -> JSONResponse:
        arrived = int(time.time())
        route = self.routes.get(token)
        if route is None:
            return error_response(404)
        try:
            body = json.loads(await request.body())
            if not isinstance(body, dict) or body.get("stream"):
                raise ValueError
            n = int(body.get("n", 1))
            if not 1 <= n <= 8:
                raise ValueError
            if kind == "chat":
                msgs = body["messages"]
                if not isinstance(msgs, list) or not msgs:
                    raise ValueError
            elif not isinstance(body.get("prompt"), str):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return error_response(400)
        if self.count_tokens(prompt_text(body)) > self.cfg.max_prompt_tokens:
            return error_response(413)
        if route.used + n > route.budget:
            return error_response(429)
        route.used += n  # charged before forwarding: failed upstream calls still count
        async with self._sem(route.miner_hotkey):
            try:
                upstream = await self._forward(route, kind, self._rewrite(body))
                out = normalise(
                    kind,
                    upstream,
                    request_body=body,
                    claimed_model=self.cfg.claimed_model,
                    count_tokens=self.count_tokens,
                    created=arrived,
                )
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                return error_response(502)
        return JSONResponse(out)


class EpochRecords(Protocol):
    def commitment(self, epoch: int) -> Commitment | None: ...
    def reveal(self, epoch: int) -> Reveal | None: ...
    def latest_epoch(self) -> int | None: ...


def create_gateway_app(
    gw: Gateway,
    records: EpochRecords | None = None,
    trust: Callable[[], dict[str, Any]] | None = None,
) -> FastAPI:
    """``records`` (the validator's store) adds the public audit trail (Gate 2 M1): anyone can
    fetch an epoch's commitment and, once the epoch closes, its reveal and check them with
    scripts/verify_schedule.py. Handlers are async so the SQLite handle stays on one thread."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    if trust is not None:  # P4-T03 audit API (§7): public, read-only

        @app.get("/trust")
        async def trust_all() -> JSONResponse:
            return JSONResponse(trust())

        @app.get("/trust/{endpoint_id}")
        async def trust_one(endpoint_id: str) -> JSONResponse:
            t = trust()
            hit = next((e for e in t["endpoints"] if e["endpoint_id"] == endpoint_id), None)
            if hit is None:
                return JSONResponse({"error": "unknown endpoint"}, status_code=404)
            return JSONResponse({**{k: v for k, v in t.items() if k != "endpoints"}, **hit})

    if records is not None:

        @app.get("/epochs/latest")
        async def latest() -> JSONResponse:
            e = records.latest_epoch()
            if e is None:
                return JSONResponse({"error": "no epochs yet"}, status_code=404)
            return JSONResponse({"epoch": e})

        @app.get("/epochs/{epoch}/commitment")
        async def commitment(epoch: int) -> JSONResponse:
            c = records.commitment(epoch)
            if c is None:
                return JSONResponse({"error": "unknown epoch"}, status_code=404)
            return JSONResponse(c.model_dump(mode="json"))

        @app.get("/epochs/{epoch}/reveal")
        async def reveal(epoch: int) -> JSONResponse:
            r = records.reveal(epoch)  # only after the epoch's verdicts are in
            if r is None:
                return JSONResponse({"error": "not revealed yet"}, status_code=404)
            return JSONResponse(r.model_dump(mode="json"))

    @app.post("/e/{token}/v1/chat/completions")
    async def chat(token: str, request: Request) -> JSONResponse:
        return await gw.handle(token, "chat", request)

    @app.post("/e/{token}/v1/completions")
    async def completions(token: str, request: Request) -> JSONResponse:
        return await gw.handle(token, "text", request)

    return app
