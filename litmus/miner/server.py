"""Miner HTTP service (P2-T02). Chain-free: authentication and response signing are
injected (litmus.chain.auth provides the btauth/1 implementations).

- ``POST /audit``: a validator-signed `AuditBatch`. Returns 202 immediately and audits all
  tasks concurrently in the background, each paced over the window up to the deadline.
- ``GET /verdicts/{epoch}``: the same validator polls. 202 while pending; then 200 with the
  `VerdictBatch` (completed audits only if the deadline passed), signed by the miner's hotkey
  and addressed to that validator.
Fail closed: an unauthenticated caller gets 401/403 and no work is done.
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

from litmus.miner.engines.live import Query
from litmus.protocol import AuditBatch, AuditTask, AuditVerdict, VerdictBatch

Authenticate = Callable[[Request, bool], Awaitable[str]]  # -> caller hotkey; raises w/ .status
SignResponse = Callable[[bytes, str, str], dict[str, str]]  # (body, path, receiver) -> headers
QueryFactory = Callable[[AuditTask], Query]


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
        margin_s: float = 60.0,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.hotkey = hotkey
        self.auditor = auditor
        self.query_factory = query_factory
        self.margin_s = margin_s
        self.wall_clock, self.sleep, self.clock = wall_clock, sleep, clock
        self.jobs: dict[tuple[str, int], EpochJob] = {}

    def accept(self, validator: str, batch: AuditBatch) -> bool:
        key = (validator, batch.epoch)
        old = self.jobs.get(key)
        if old is not None:
            if old.batch.h_seed == batch.h_seed:
                return False  # idempotent: a re-sent batch doesn't start a second audit
            if old.task is not None:  # same epoch id, new commitment (e.g. validator restart)
                old.task.cancel()
        window = max(1.0, batch.deadline_unix - self.wall_clock() - self.margin_s)
        job = EpochJob(batch=batch)
        self.jobs[key] = job

        async def run_one(t: AuditTask) -> None:
            try:
                v = await self.auditor.audit(
                    t, self.query_factory(t), window_s=window, sleep=self.sleep, clock=self.clock
                )
            except Exception as e:  # one failed audit mustn't sink the batch; record it
                job.errors.append(f"{t.token}: {e!r}")
                return
            job.verdicts[t.token] = v

        async def run_all() -> None:
            await asyncio.gather(*(run_one(t) for t in batch.tasks))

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
        return VerdictBatch(
            epoch=epoch,
            miner_hotkey=self.hotkey,
            verdicts=tuple(
                job.verdicts[t.token] for t in job.batch.tasks if t.token in job.verdicts
            ),
        )


def create_miner_app(
    service: MinerService, authenticate: Authenticate, sign_response: SignResponse
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    async def _auth(request: Request) -> str | JSONResponse:
        try:
            return await authenticate(request, True)  # validator-only routes
        except Exception as e:  # fail closed
            return JSONResponse(
                status_code=int(getattr(e, "status", 401)), content={"error": "unauthorized"}
            )

    @app.get("/health")
    async def health() -> dict[str, str]:  # unauthenticated liveness + identity check
        return {"hotkey": service.hotkey}

    @app.post("/audit")
    async def audit(request: Request) -> Response:
        caller = await _auth(request)
        if isinstance(caller, JSONResponse):
            return caller
        try:
            batch = AuditBatch.model_validate_json(await request.body())
        except ValueError:
            return JSONResponse(status_code=400, content={"error": "invalid batch"})
        started = service.accept(caller, batch)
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
