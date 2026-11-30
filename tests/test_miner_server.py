"""P2-T02 acceptance: local end-to-end with fake (dev) keys. Validator -> signed AuditBatch ->
miner service -> paced queries through the gateway to the decoy farm -> signed verdicts."""

import asyncio
import hashlib
import json
import random
import types

import pytest

bt = pytest.importorskip("bittensor")

import httpx  # noqa: E402

from litmus.chain.auth import (  # noqa: E402
    AuthFailure,
    CallerPolicy,
    RequestAuthenticator,
    fastapi_authenticator,
    sign_request,
    sign_response,
    verify_response,
)
from litmus.config import LitmusConfig  # noqa: E402
from litmus.decoys.engine import FakeEngine  # noqa: E402
from litmus.decoys.server import DecoyFarm, create_decoy_app  # noqa: E402
from litmus.gateway.router import (  # noqa: E402
    Gateway,
    GatewayConfig,
    Route,
    Upstream,
    create_gateway_app,
    mint_token,
)
from litmus.miner.engines.calibrate import Calibration  # noqa: E402
from litmus.miner.engines.live import LiveAuditor  # noqa: E402
from litmus.miner.engines.prompts import prompt_pool  # noqa: E402
from litmus.miner.engines.ref_cache import RefCache  # noqa: E402
from litmus.miner.server import MinerService, create_miner_app  # noqa: E402
from litmus.protocol import (  # noqa: E402
    AuditBatch,
    AuditTask,
    EpochSchedule,
    ScheduleEntry,
    Variant,
    VerdictBatch,
)

CFG = LitmusConfig(_env_file=None)
KP = bt.sp_core.Keypair
ALICE, BOB, CHARLIE, EVE = (
    KP.create_from_uri(u) for u in ("//Alice", "//Bob", "//Charlie", "//Eve")
)
VALIDATORS = {ALICE.ss58_address, EVE.ss58_address}
POLICY = CallerPolicy.of(
    registered=VALIDATORS | {BOB.ss58_address, CHARLIE.ss58_address}, validators=VALIDATORS
)


def GW_ONLY(validator: str, url: str) -> bool:
    return url.startswith("http://gw/")


def signer(kp):
    return types.SimpleNamespace(hotkey=kp, coldkey=kp, coldkeypub=kp)


class FakeTime:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.t += s
        await asyncio.sleep(0)


def stable_score(prompt: str, text: str) -> float:
    return int(hashlib.sha256(f"{prompt}|{text}".encode()).hexdigest()[:6], 16) / 16**6 - 2.0


def build_world(ft: FakeTime):
    farm = DecoyFarm(
        FakeEngine(),
        claimed_model=CFG.claimed_model,
        max_tokens_cap=CFG.max_tokens,
        lora_rank=8,
        perturbed_b_stds=CFG.perturbed_b_stds,
        quantized_b_std=CFG.quantized_lora_b_std,
        sleep=lambda s: None,
    )
    variants = [Variant.HONEST, Variant.QUANTIZED, Variant.EVADER]
    entries, routes, tasks = [], {}, []
    for i, v in enumerate(variants):
        farm_tok = f"farm{i:03d}" + "x" * 16
        kw = {} if v is Variant.HONEST else {"lora_seed": i}
        entries.append(
            ScheduleEntry(token=farm_tok, miner_hotkey=BOB.ss58_address, variant=v, **kw)
        )
        pub = mint_token()
        routes[pub] = Route(BOB.ss58_address, Upstream("decoy", farm_tok), CFG.budget_b)
        tasks.append(
            AuditTask(
                token=pub,
                endpoint_url=f"http://gw/e/{pub}/v1",
                claimed_model=CFG.claimed_model,
                budget_b=CFG.budget_b,
                max_tokens=CFG.max_tokens,
            )
        )
    farm.load_epoch(
        EpochSchedule(
            epoch=5,
            randomness_block=1,
            randomness_block_hash="0x",
            pi=0.6,
            audited_miners=(BOB.ss58_address,),
            honest_flash_attn=False,
            entries=tuple(entries),
        )
    )
    gw = Gateway(
        cfg=GatewayConfig(
            claimed_model=CFG.claimed_model,
            t_min=CFG.t_min,
            max_tokens_cap=CFG.max_tokens,
            max_prompt_tokens=CFG.max_prompt_tokens,
        ),
        count_tokens=lambda s: len(s.split()),
        decoy_client=httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_decoy_app(farm)), base_url="http://farm"
        ),
        real_client=httpx.AsyncClient(),
    )
    gw.load_epoch(routes)
    gw_app = create_gateway_app(gw)

    def query_factory(task: AuditTask):
        async def q(prompt: str) -> str:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=gw_app), base_url="http://gw"
            ) as c:
                r = await c.post(
                    task.endpoint_url.replace("http://gw", "") + "/chat/completions",
                    json={
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": CFG.max_tokens,
                        "temperature": CFG.t_min,
                    },
                )
                r.raise_for_status()
                return str(r.json()["choices"][0]["message"]["content"])

        return q

    rng = random.Random(0)
    pool = prompt_pool(seed=0, size=40)
    cache = RefCache(prompts=pool, temperature=CFG.t_min, max_tokens=CFG.max_tokens)
    cache.ll = {p: [rng.gauss(-1.5, 0.2) for _ in range(32)] for p in pool}
    auditor = LiveAuditor(
        cache,
        stable_score,
        Calibration(a=-1.9, b=1.16),
        burst_limit=CFG.evader_burst_threshold(),
        seed=1,
    )
    batch = AuditBatch(
        epoch=5, h_seed="0" * 64, deadline_unix=ft.t + CFG.audit_deadline_s, tasks=tuple(tasks)
    )
    return gw, auditor, query_factory, batch


async def test_end_to_end_signed_audit_round_trip() -> None:
    ft = FakeTime()
    gw, auditor, query_factory, batch = build_world(ft)
    service = MinerService(
        BOB.ss58_address,
        auditor,
        query_factory,
        endpoint_ok=GW_ONLY,
        margin_s=60.0,
        wall_clock=ft,
        sleep=ft.sleep,
        clock=ft,
    )
    authn = RequestAuthenticator(BOB.ss58_address, POLICY, max_age_s=10**9)  # fake clock
    app = create_miner_app(
        service,
        fastapi_authenticator(authn),
        lambda body, path, rcv: sign_response(signer(BOB), path=path, body=body, receiver_ss58=rcv),
    )
    body = batch.model_dump_json().encode()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://miner"
    ) as c:

        async def call(method: str, path: str, data: bytes, kp) -> httpx.Response:
            h = (
                sign_request(
                    signer(kp), method=method, path=path, body=data, receiver_ss58=BOB.ss58_address
                )
                if kp
                else {}
            )
            return await c.request(method, path, content=data, headers=h)

        assert (await call("POST", "/audit", body, None)).status_code == 401  # unsigned
        assert (await call("POST", "/audit", body, CHARLIE)).status_code == 403  # no permit
        assert not service.jobs  # fail closed: no work started
        r = await call("POST", "/audit", body, ALICE)
        assert r.status_code == 202 and r.json() == {"epoch": 5, "accepted": 3, "started": True}
        assert (await call("POST", "/audit", body, ALICE)).json()["started"] is False
        assert (await call("GET", "/verdicts/5", b"", EVE)).status_code == 404  # not Eve's
        for _ in range(500):
            r = await call("GET", "/verdicts/5", b"", ALICE)
            if r.status_code == 200:
                break
            assert r.status_code == 202
            await asyncio.sleep(0.01)
        assert r.status_code == 200
        verify_response(
            r.headers,
            r.content,
            path="/verdicts/5",
            self_hotkey_ss58=ALICE.ss58_address,
            expected_sender=BOB.ss58_address,
        )
        with pytest.raises(AuthFailure):  # a tampered body no longer verifies
            verify_response(
                r.headers,
                r.content.replace(b"0.", b"0.9"),
                path="/verdicts/5",
                self_hotkey_ss58=ALICE.ss58_address,
                expected_sender=BOB.ss58_address,
            )
        vb = VerdictBatch.model_validate_json(r.content)
        assert {v.token for v in vb.verdicts} == {t.token for t in batch.tasks}
        assert vb.miner_hotkey == BOB.ss58_address
        for v in vb.verdicts:
            assert 0.0 <= v.p_substituted <= 1.0 and v.n_queries == CFG.budget_b
            assert gw.queries_used(v.token) == v.n_queries <= CFG.budget_b
            assert (v.method or "").startswith("loglik-perm")
        assert ft.t <= batch.deadline_unix  # paced within the window
        _ = json.loads(r.content)


async def test_same_epoch_new_commitment_replaces_job() -> None:
    ft = FakeTime()
    _, auditor, query_factory, batch = build_world(ft)
    svc = MinerService(
        BOB.ss58_address,
        auditor,
        query_factory,
        endpoint_ok=GW_ONLY,
        wall_clock=ft,
        sleep=ft.sleep,
        clock=ft,
    )
    assert svc.accept(ALICE.ss58_address, batch) is True
    assert svc.accept(ALICE.ss58_address, batch) is False  # resend: idempotent
    first = svc.jobs[(ALICE.ss58_address, batch.epoch)].task
    fresh = batch.model_copy(update={"h_seed": "1" * 64})
    assert svc.accept(ALICE.ss58_address, fresh) is True  # restart: new job, old one cancelled
    await asyncio.sleep(0)
    assert first is not None and (first.cancelled() or first.done())
    assert svc.jobs[(ALICE.ss58_address, batch.epoch)].batch.h_seed == "1" * 64
    svc.jobs[(ALICE.ss58_address, batch.epoch)].task.cancel()  # type: ignore[union-attr]


class _NeverAuditor:
    async def audit(self, task, query, *, window_s, sleep, clock):
        await asyncio.Event().wait()  # runs until cancelled


def _task(url: str = "http://gw/e/x/v1", budget: int = CFG.budget_b) -> AuditTask:
    return AuditTask(
        token="t" * 20,
        endpoint_url=url,
        claimed_model=CFG.claimed_model,
        budget_b=budget,
        max_tokens=CFG.max_tokens,
    )


def _svc(ft: FakeTime) -> MinerService:
    return MinerService(
        BOB.ss58_address,
        _NeverAuditor(),
        lambda t: None,  # type: ignore[arg-type,return-value]
        endpoint_ok=GW_ONLY,
        wall_clock=ft,
    )


async def test_batches_over_the_limits_are_rejected() -> None:
    from litmus.miner.server import Rejected

    ft = FakeTime()
    svc = _svc(ft)
    ok = AuditBatch(epoch=1, h_seed="0" * 64, deadline_unix=ft.t + 600, tasks=(_task(),))
    bad = [
        ok.model_copy(update={"tasks": tuple(_task() for _ in range(CFG.k_decoys + 4))}),
        ok.model_copy(update={"tasks": (_task(budget=CFG.budget_b + 1),)}),
        ok.model_copy(update={"deadline_unix": ft.t + 10 * CFG.audit_deadline_s}),
        ok.model_copy(update={"deadline_unix": ft.t - 1}),
        ok.model_copy(update={"tasks": (_task(url="http://169.254.169.254/latest"),)}),
    ]
    for b in bad:
        with pytest.raises(Rejected):
            svc.accept(ALICE.ss58_address, b)
    assert not svc.jobs
    assert svc.accept(ALICE.ss58_address, ok) is True
    for job in svc.jobs.values():
        job.task.cancel()  # type: ignore[union-attr]


async def test_new_epoch_cancels_old_job_and_old_results_are_evicted() -> None:
    ft = FakeTime()
    svc = _svc(ft)
    v = ALICE.ss58_address
    for e in range(1, 7):
        b = AuditBatch(epoch=e, h_seed="0" * 64, deadline_unix=ft.t + 600, tasks=(_task(),))
        assert svc.accept(v, b)
        await asyncio.sleep(0)
    for _ in range(10):  # let cancellations propagate through wait_for/gather
        await asyncio.sleep(0)
    live = [k for k, j in svc.jobs.items() if j.task is not None and not j.task.done()]
    assert live == [(v, 6)]  # one live job per validator
    assert sorted(e for _, e in svc.jobs) == [4, 5, 6]  # keep_epochs = 3
    ft.t += 601  # past the deadline: the poll cancels the job and returns partial results
    res = svc.result(v, 6)
    assert res is not None and res.verdicts == ()
    for _ in range(10):
        await asyncio.sleep(0)
    assert svc.jobs[(v, 6)].task.done()  # type: ignore[union-attr]


async def test_body_cap_and_unregistered_caller_rejected_before_verification() -> None:
    ft = FakeTime()
    authn = RequestAuthenticator(BOB.ss58_address, POLICY)
    app = create_miner_app(
        _svc(ft), fastapi_authenticator(authn), lambda *a: {}, max_body_bytes=1000
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://miner"
    ) as c:
        big = b"x" * 2000
        h = sign_request(
            signer(ALICE), method="POST", path="/audit", body=big, receiver_ss58=BOB.ss58_address
        )
        assert (await c.post("/audit", content=big, headers=h)).status_code == 413

        async def chunks():  # no Content-Length (chunked)
            yield b"{}"

        assert (await c.post("/audit", content=chunks(), headers=h)).status_code == 411
        stranger = KP.create_from_uri("//Ferdie")
        h = sign_request(
            signer(stranger),
            method="POST",
            path="/audit",
            body=b"{}",
            receiver_ss58=BOB.ss58_address,
        )
        r = await c.post("/audit", content=b"{}", headers=h)
        assert r.status_code == 403
        nonces = authn.nonces
        assert not getattr(nonces, "_seen", None) and not getattr(nonces, "_entries", None)
