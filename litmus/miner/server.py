"""Miner HTTP service (P2-T02). Chain-free: authentication and response signing are
injected (litmus.chain.auth provides the btauth/1 implementations).

- ``POST /audit``: a validator-signed `AuditBatch`. Returns 202 immediately and audits all
  tasks concurrently in the background, each paced over the window up to the deadline.
- ``GET /verdicts/{epoch}``: the same validator polls. 202 while pending; then 200 with the
  `VerdictBatch` (completed audits only if the deadline passed), signed by the miner's hotkey
  and addressed to that validator.
Fail closed: an unauthenticated caller gets 401/403 and no work is done.

Hardening (Gate 2 M2/M3): a batch over the protocol's limits (task count, per-task budget and
max_tokens, deadline window) or with an endpoint outside the allow-list is rejected (422), so a
permit holder can't make the miner do unbounded work or fetch arbitrary URLs. Each validator
has one live job: a new epoch cancels the previous one; a job is cancelled at its deadline;
old results are evicted. POST bodies need a Content-Length within ``max_body_bytes``.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from litmus.config import LitmusConfig
from litmus.miner.engines.live import Query
from litmus.protocol import AuditBatch, AuditTask, AuditVerdict, VerdictBatch

Authenticate = Callable[[Request, bool], Awaitable[str]]  # -> caller hotkey; raises w/ .status
SignResponse = Callable[[bytes, str, str], dict[str, str]]  # (body, path, receiver) -> headers
QueryFactory = Callable[[AuditTask], Query]
EndpointCheck = Callable[[str, str], bool]  # (validator hotkey, endpoint_url) -> allowed


class Rejected(ValueError):
    """The batch breaks the protocol limits; nothing is started."""


@dataclass(frozen=True)
class BatchLimits:
    max_tasks: int
    max_budget: int
    max_tokens: int
    max_window_s: float  # deadline at most this far ahead
    keep_epochs: int = 3  # finished jobs kept per validator for late polls

    @classmethod
    def from_config(cls, cfg: LitmusConfig, slack_s: float = 300.0) -> BatchLimits:
        return cls(
            max_tasks=cfg.k_decoys + cfg.m_real_max,
            max_budget=cfg.budget_b,
            max_tokens=cfg.max_tokens,
            max_window_s=cfg.audit_deadline_s + slack_s,
        )


class Auditor:  # protocol-like: LiveAuditor or any engine with this method
    async def audit(
        self,
        task: AuditTask,
        query: Query,
        *,
        window_s: float,
        sleep: Callable[[float], Awaitable[None]],
        clock: Callable[[], float],
    ) -> AuditVerdict:  # pragma: no cover
        raise NotImplementedError


@dataclass
class EpochJob:
    batch: AuditBatch
    verdicts: dict[str, AuditVerdict] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)  # audits that raised (not hidden)
    task: asyncio.Task[None] | None = None


class MinerService:
    def __init__(
        self,
        hotkey: str,
        auditor: Any,
        query_factory: QueryFactory,
        *,
        endpoint_ok: EndpointCheck,
        limits: BatchLimits | None = None,
        margin_s: float = 60.0,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        log: Callable[[str], None] = lambda s: print(s, flush=True),
    ) -> None:
        self.hotkey = hotkey
        self.auditor = auditor
        self.query_factory = query_factory
        self.endpoint_ok = endpoint_ok
        self.limits = limits or BatchLimits.from_config(LitmusConfig())
        self.margin_s = margin_s
        self.wall_clock, self.sleep, self.clock, self.log = wall_clock, sleep, clock, log
        self.jobs: dict[tuple[str, int], EpochJob] = {}

    def check(self, validator: str, batch: AuditBatch) -> None:
        lim, now = self.limits, self.wall_clock()
        if len(batch.tasks) > lim.max_tasks:
            raise Rejected(f"too many tasks ({len(batch.tasks)} > {lim.max_tasks})")
        if not now < batch.deadline_unix <= now + lim.max_window_s:
            raise Rejected("deadline outside the allowed window")
        for t in batch.tasks:
            if t.budget_b > lim.max_budget or t.max_tokens > lim.max_tokens:
                raise Rejected("task budget or max_tokens over the protocol limit")
            if not self.endpoint_ok(validator, t.endpoint_url):
                raise Rejected("endpoint not on this validator's allow-list")

    def _evict(self, validator: str, keep_epoch: int) -> None:
        mine = sorted(e for (v, e) in self.jobs if v == validator)
        for e in mine:
            job = self.jobs[(validator, e)]
            if e != keep_epoch and job.task is not None and not job.task.done():
                job.task.cancel()  # one live job per validator
        for e in mine[: max(0, len(mine) - self.limits.keep_epochs)]:
            if e != keep_epoch:
                del self.jobs[(validator, e)]

    def accept(self, validator: str, batch: AuditBatch) -> bool:
        """Raises `Rejected` if the batch breaks the limits; False for an idempotent resend."""
        key = (validator, batch.epoch)
        old = self.jobs.get(key)
        if old is not None and old.batch.h_seed == batch.h_seed:
            return False  # idempotent: a re-sent batch doesn't start a second audit
        self.check(validator, batch)
        if old is not None and old.task is not None:  # same epoch id, new commitment
            old.task.cancel()
        window = max(1.0, batch.deadline_unix - self.wall_clock() - self.margin_s)
        job = EpochJob(batch=batch)
        self.jobs[key] = job
        self._evict(validator, batch.epoch)

        async def run_one(t: AuditTask) -> None:
            try:
                v = await self.auditor.audit(
                    t, self.query_factory(t), window_s=window, sleep=self.sleep, clock=self.clock
                )
            except Exception as e:  # one failed audit mustn't sink the batch; record it
                job.errors.append(f"{t.token}: {e!r}")
                self.log(f"epoch {batch.epoch}: audit {t.token[:8]} failed: {e!r}")
                return
            job.verdicts[t.token] = v

        async def run_all() -> None:
            # hard stop at the deadline (real time), whatever the auditor does
            timeout = max(1.0, batch.deadline_unix - self.wall_clock())
            try:
                await asyncio.wait_for(asyncio.gather(*(run_one(t) for t in batch.tasks)), timeout)
            except TimeoutError:
                job.errors.append("deadline reached")
                self.log(f"epoch {batch.epoch}: deadline reached, {len(job.verdicts)} done")

        job.task = asyncio.get_running_loop().create_task(run_all())
        return True

    def result(self, validator: str, epoch: int) -> VerdictBatch | None:
        """None while pending (before the deadline and not finished)."""
        job = self.jobs.get((validator, epoch))
        if job is None:
            raise KeyError(epoch)
        done = job.task is not None and job.task.done()
        if not done and self.wall_clock() < job.batch.deadline_unix:
            return None
        if not done and job.task is not None:
            job.task.cancel()  # deadline passed: report what's finished, stop the rest
        return VerdictBatch(
            epoch=epoch,
            miner_hotkey=self.hotkey,
            verdicts=tuple(
                job.verdicts[t.token] for t in job.batch.tasks if t.token in job.verdicts
            ),
        )


def create_miner_app(
    service: MinerService,
    authenticate: Authenticate,
    sign_response: SignResponse,
    *,
    max_body_bytes: int = 256 * 1024,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def _auth(request: Request) -> str | JSONResponse:
        if request.method == "POST":  # bound the body before reading it (Gate 2 M3)
            n = request.headers.get("content-length")
            if n is None or not n.isdigit():
                return JSONResponse(status_code=411, content={"error": "length required"})
            if int(n) > max_body_bytes:
                return JSONResponse(status_code=413, content={"error": "body too large"})
        try:
            return await authenticate(request, True)  # validator-only routes
        except Exception as e:  # fail closed
            return JSONResponse(
                status_code=int(getattr(e, "status", 401)), content={"error": "unauthorized"}
            )

    @app.get("/health")
    async def health(request: Request) -> Response:
        """D27: a validator-signed request gets a reply signed by this miner's hotkey, so
        only the real hotkey owner can count as responsive."""
        caller = await _auth(request)
        if isinstance(caller, JSONResponse):
            return caller
        body = json.dumps({"hotkey": service.hotkey}, separators=(",", ":")).encode()
        headers = sign_response(body, "/health", caller)
        return Response(content=body, media_type="application/json", headers=headers)

    @app.post("/audit")
    async def audit(request: Request) -> Response:
        caller = await _auth(request)
        if isinstance(caller, JSONResponse):
            return caller
        try:
            batch = AuditBatch.model_validate_json(await request.body())
        except ValueError:
            return JSONResponse(status_code=400, content={"error": "invalid batch"})
        try:
            started = service.accept(caller, batch)
        except Rejected as e:
            return JSONResponse(status_code=422, content={"error": str(e)})
        return JSONResponse(
            status_code=202,
            content={"epoch": batch.epoch, "accepted": len(batch.tasks), "started": started},
        )

    @app.get("/verdicts/{epoch}")
    async def verdicts(epoch: int, request: Request) -> Response:
        caller = await _auth(request)
        if isinstance(caller, JSONResponse):
            return caller
        try:
            res = service.result(caller, epoch)
        except KeyError:
            return JSONResponse(status_code=404, content={"error": "unknown epoch"})
        if res is None:
            return JSONResponse(status_code=202, content={"status": "pending"})
        body = json.dumps(
            res.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode()
        headers = sign_response(body, f"/verdicts/{epoch}", caller)
        return Response(content=body, media_type="application/json", headers=headers)

    return app
