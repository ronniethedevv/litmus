"""OpenAI-compatible decoy server (docs/02 §2.1; architecture: decoys/server.py).

Routes: ``POST /decoy/{token}/v1/chat/completions`` and ``/decoy/{token}/v1/completions``.
The gateway (P1-T05) sits in front: opaque per-miner URLs, budget, temperature floor and
secret seeds (D9), and response normalisation. Every variant goes through exactly the same
code path and response builder, so the serving stack can't reveal the variant.
"""

from __future__ import annotations

import random
import secrets
import time
from collections.abc import Callable, Collection
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from litmus.decoys.engine import Engine
from litmus.decoys.evader import AuditDetector
from litmus.decoys.latency import LatencyProfile
from litmus.decoys.variants import SUPPORTED, honest_route, route_for, task_rng
from litmus.protocol import EpochSchedule, ScheduleEntry, Variant

CALIBRATION_PROMPTS = (
    "Say hello.",
    "Name a colour.",
    "Write one sentence about the sea.",
    "Count from one to five.",
)

SYSTEM_FINGERPRINT = "fp_0a1b2c3d4e"


class _Req(BaseModel):
    model_config = ConfigDict(extra="ignore")
    model: str | None = None
    max_tokens: int | None = Field(default=None, ge=1)
    temperature: float = Field(default=1.0, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    seed: int | None = None
    n: int = Field(default=1, ge=1, le=8)
    stream: bool = False


class Message(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: str
    content: str


class ChatRequest(_Req):
    messages: list[Message] = Field(min_length=1)


class CompletionRequest(_Req):
    prompt: str


class DecoyFarm:
    """Holds the current epoch's decoys and answers requests for them."""

    def __init__(
        self,
        engine: Engine,
        *,
        claimed_model: str,
        max_tokens_cap: int,
        lora_rank: int,
        perturbed_b_stds: tuple[float, ...],
        quantized_b_std: float,
        has_other_family: bool = False,
        evader_repeat_r: int = 3,
        evader_window_s: float = 600.0,
        evader_burst_threshold: int = 4,
        evader_burst_window_s: float = 60.0,
        benchmark_hashes: Collection[str] = frozenset(),
        latency_window: int = 200,
        latency_calibration_requests: int = 4,
        latency_headroom: float = 0.25,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.engine = engine
        self.claimed_model = claimed_model
        self.max_tokens_cap = max_tokens_cap
        self.lora_rank = lora_rank
        self.perturbed_b_stds = perturbed_b_stds
        self.quantized_b_std = quantized_b_std
        self.has_other_family = has_other_family
        self._evader_cfg = (
            evader_repeat_r,
            evader_window_s,
            evader_burst_threshold,
            evader_burst_window_s,
        )
        self._benchmark_hashes = frozenset(benchmark_hashes)
        self._latency_window = latency_window
        self._calib_n = latency_calibration_requests
        self._clock = clock
        self._sleep = sleep
        self._entries: dict[str, ScheduleEntry] = {}
        self._rngs: dict[str, random.Random] = {}
        self._detectors: dict[str, AuditDetector] = {}
        self.latency = LatencyProfile(window=latency_window)
        self._pad_rng = random.Random(secrets.randbits(64))
        self.latency_headroom = latency_headroom
        self.unmaskable = 0  # responses that took longer than their padding target (D22)
        self.responses = 0
        self.overflow_by_token: dict[str, int] = {}

    def load_epoch(
        self, schedule: EpochSchedule, evader: tuple[int, float, int] | None = None
    ) -> None:
        """``evader`` = (repeat R, window s, burst threshold) for this epoch (D23); the
        validator passes the schedule's secret values; None keeps the constructor defaults."""
        entries = {e.token: e for e in schedule.entries if not e.real_endpoint}
        for e in entries.values():
            if e.variant not in SUPPORTED:
                raise ValueError(f"unsupported variant {e.variant}")
            if e.variant == "other_family" and not self.has_other_family:
                raise ValueError("other_family decoy scheduled but no other-family model loaded")
        self._entries = entries
        self._rngs = {t: task_rng(e) for t, e in entries.items()}
        r, w, bt, bw = self._evader_cfg
        if evader is not None:  # D23: this epoch's secret thresholds (repeat R, window W, burst)
            r, w, bt = evader
        self._detectors = {
            t: AuditDetector(r, w, bt, bw, self._benchmark_hashes)
            for t, e in entries.items()
            if e.variant is Variant.EVADER
        }
        self.latency = LatencyProfile(window=self._latency_window)
        self._calibrate()

    def _calibrate(self) -> None:
        """Warm up the honest latency profile for this epoch's serving settings."""
        for i in range(self._calib_n):
            self._timed(
                honest_route(self.lora_rank),
                messages=[{"role": "user", "content": CALIBRATION_PROMPTS[i % 4]}],
                prompt=None,
                max_tokens=self.max_tokens_cap,
                temperature=1.0,
                top_p=1.0,
                seed=secrets.randbits(31),
            )

    def _timed(self, route: Any, **kw: Any) -> tuple[Any, float]:
        t0 = self._clock()
        c = self.engine.complete(route, **kw)
        dt = self._clock() - t0
        self.latency.add(c.prompt_tokens, c.completion_tokens, dt)  # all routes (D22)
        return c, dt

    def tokens(self) -> frozenset[str]:
        return frozenset(self._entries)

    def generate(
        self,
        token: str,
        *,
        messages: list[dict[str, str]] | None,
        prompt: str | None,
        req: _Req,
    ) -> list[tuple[str, int, int, str]]:
        entry = self._entries.get(token)
        if entry is None:
            raise KeyError(token)
        max_tokens = min(req.max_tokens or self.max_tokens_cap, self.max_tokens_cap)
        base_seed = req.seed if req.seed is not None else secrets.randbits(31)
        audit_like = False
        detector = self._detectors.get(token)
        if detector is not None:
            text = (
                prompt
                if prompt is not None
                else "\n".join(m["content"] for m in messages or [])  # content only
            )
            audit_like = detector.observe(text, n=req.n, now=self._clock())
        out = []
        for i in range(req.n):
            route = route_for(
                entry,
                self._rngs[token],
                lora_rank=self.lora_rank,
                perturbed_b_stds=self.perturbed_b_stds,
                quantized_b_std=self.quantized_b_std,
                audit_like=audit_like,
            )
            c, dt = self._timed(
                route,
                messages=messages,
                prompt=prompt,
                max_tokens=max_tokens,
                temperature=req.temperature,
                top_p=req.top_p,
                seed=base_seed + i,
            )
            # D22: every response, honest included, is padded to a common target drawn from
            # the all-routes latency profile (+ headroom), so time carries no variant signal.
            target = self.latency.target(
                c.prompt_tokens, c.completion_tokens, self._pad_rng, self.latency_headroom
            )
            if target > dt:
                self._sleep(target - dt)  # outside the engine lock
            else:
                self.unmaskable += 1
                self.overflow_by_token[token] = self.overflow_by_token.get(token, 0) + 1
            self.responses += 1
            out.append((c.text, c.prompt_tokens, c.completion_tokens, c.finish_reason))
        return out


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "message": message,
                "type": "invalid_request_error",
                "param": None,
                "code": None,
            }
        },
    )


def create_decoy_app(farm: DecoyFarm) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(HTTPException)
    async def _http_exc(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, str(exc.detail))

    def _run(token: str, req: _Req, messages: Any, prompt: Any) -> list[tuple[str, int, int, str]]:
        if req.stream:
            raise HTTPException(400, "Streaming is not supported.")
        try:
            return farm.generate(token, messages=messages, prompt=prompt, req=req)
        except KeyError:
            raise HTTPException(404, "The model endpoint does not exist.") from None

    def _usage(results: list[tuple[str, int, int, str]]) -> dict[str, int]:
        prompt_tokens = results[0][1]
        completion = sum(r[2] for r in results)
        return {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion,
            "total_tokens": prompt_tokens + completion,
        }

    @app.post("/decoy/{token}/v1/chat/completions")
    def chat(token: str, req: ChatRequest) -> dict[str, Any]:
        msgs = [{"role": m.role, "content": m.content} for m in req.messages]
        results = _run(token, req, msgs, None)
        return {
            "id": "chatcmpl-" + secrets.token_hex(12),
            "object": "chat.completion",
            "created": int(time.time()),
            "model": farm.claimed_model,
            "system_fingerprint": SYSTEM_FINGERPRINT,
            "choices": [
                {
                    "index": i,
                    "message": {"role": "assistant", "content": text},
                    "logprobs": None,
                    "finish_reason": fr,
                }
                for i, (text, _, _, fr) in enumerate(results)
            ],
            "usage": _usage(results),
        }

    @app.post("/decoy/{token}/v1/completions")
    def completions(token: str, req: CompletionRequest) -> dict[str, Any]:
        results = _run(token, req, None, req.prompt)
        return {
            "id": "cmpl-" + secrets.token_hex(12),
            "object": "text_completion",
            "created": int(time.time()),
            "model": farm.claimed_model,
            "system_fingerprint": SYSTEM_FINGERPRINT,
            "choices": [
                {"index": i, "text": text, "logprobs": None, "finish_reason": fr}
                for i, (text, _, _, fr) in enumerate(results)
            ],
            "usage": _usage(results),
        }

    return app
