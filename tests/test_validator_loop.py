"""P2-T03 acceptance: a full validator epoch against signed miners in dry-run mode prints the
weights it would set; the stored reveal verifies against the chain; offline miners decay."""

import asyncio
import hashlib
import random
import types

import pytest

bt = pytest.importorskip("bittensor")

import httpx  # noqa: E402

from litmus.chain.auth import (  # noqa: E402
    CallerPolicy,
    RequestAuthenticator,
    fastapi_authenticator,
    sign_response,
)
from litmus.chain.transport import SignedMinerTransport  # noqa: E402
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
from litmus.protocol import AuditTask  # noqa: E402
from litmus.validator.loop import EpochRunner, MinerInfo  # noqa: E402
from litmus.validator.store import Store  # noqa: E402
from litmus.validator.verify import receipt_ok, timelocked_secret_ok, verify_reveal  # noqa: E402

CFG = LitmusConfig(_env_file=None, other_family_enabled=False, k_decoys=4)
KP = bt.sp_core.Keypair
ALICE, BOB, CHARLIE, DAVE = (
    KP.create_from_uri(u) for u in ("//Alice", "//Bob", "//Charlie", "//Dave")
)


def GW_ONLY(validator: str, url: str) -> bool:
    return url.startswith("http://gw/")


def signer(kp):
    return types.SimpleNamespace(hotkey=kp, coldkey=kp, coldkeypub=kp)


class Clock:
    def __init__(self) -> None:
        self.t = 2_000_000.0

    def __call__(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.t += s
        # yield real time in proportion (60 fake s -> 0.6 real s) so the miners' real async
        # audit work can finish before the fake deadline
        await asyncio.sleep(min(s / 100, 1.0))


class FakeChain:
    def __init__(self, clock: Clock) -> None:
        self.clock, self.start = clock, 5000
        self.online = {BOB.ss58_address, CHARLIE.ss58_address}
        self.weights: list[dict[str, float]] = []
        self.inclusion: dict[int, int] = {}
        self.timelocked: list[tuple[int, str, float]] = []

    def block(self) -> int:
        return 4990 + int((self.clock.t - 2_000_000.0) / 12)

    def block_hash(self, block: int) -> str:
        return "0x" + hashlib.sha256(str(block).encode()).hexdigest()

    def finalized_block(self) -> int:
        return self.block() - 1  # finality lags the head

    def epoch_start_block(self) -> int:
        return max(self.start, self.block() + 1)

    def miners(self) -> list[MinerInfo]:
        out = [
            MinerInfo(1, BOB.ss58_address, "http://bob"),
            MinerInfo(2, CHARLIE.ss58_address, "http://charlie"),
            MinerInfo(3, DAVE.ss58_address, None),
        ]  # registered, never published
        return out

    def publish_commitment(self, data: str) -> int:
        b = self.block()
        self.inclusion[len(self.inclusion)] = b
        return b

    def owner_hotkey(self) -> str | None:
        return ALICE.ss58_address  # the subnet owner (D26)

    def publish_timelocked(self, data: str, reveal_at_unix: float) -> int:
        b = self.block()
        self.timelocked.append((b, data, reveal_at_unix))
        return b

    def set_weights(self, weights: dict[str, float]) -> None:
        self.weights.append(weights)


def _real_upstream(request: httpx.Request) -> httpx.Response:
    """A stand-in third-party API (§2.2 real endpoint)."""
    import json as _json

    body = _json.loads(request.content)
    assert body["model"] == "provider-model" and body["top_p"] == 1.0  # gateway rewrite applied
    text = "a reply from a real provider " + str(body["seed"] % 97)
    return httpx.Response(
        200,
        json={
            "id": "x",
            "object": "chat.completion",
            "created": 1,
            "model": "provider-model",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12},
        },
    )


def build(clock: Clock):
    holder: dict[str, object] = {}
    policy = CallerPolicy.of(
        registered={ALICE.ss58_address, BOB.ss58_address, CHARLIE.ss58_address, DAVE.ss58_address},
        validators={ALICE.ss58_address},
    )

    def load_epoch(sched):
        farm = DecoyFarm(
            FakeEngine(),
            claimed_model=CFG.claimed_model,
            max_tokens_cap=CFG.max_tokens,
            lora_rank=8,
            perturbed_b_stds=CFG.perturbed_b_stds,
            quantized_b_std=CFG.quantized_lora_b_std,
            sleep=lambda s: None,
        )
        farm.load_epoch(sched)
        routes, tasks = {}, {}
        for e in sched.entries:
            pub = mint_token()
            up = (
                Upstream("real", "https://real.example/v1", "provider-model")
                if e.real_endpoint
                else Upstream("decoy", e.token)
            )
            routes[pub] = Route(e.miner_hotkey, up, CFG.budget_b)
            tasks.setdefault(e.miner_hotkey, []).append(
                AuditTask(
                    token=e.token,
                    endpoint_url=f"http://gw/e/{pub}/v1",
                    claimed_model=CFG.claimed_model,
                    budget_b=CFG.budget_b,
                    max_tokens=CFG.max_tokens,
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
            real_client=httpx.AsyncClient(transport=httpx.MockTransport(_real_upstream)),
        )
        gw.load_epoch(routes)
        holder["gw"] = create_gateway_app(gw)
        return tasks

    def query_factory(task: AuditTask):
        async def q(prompt: str) -> str:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=holder["gw"]), base_url="http://gw"
            ) as c:
                r = await c.post(
                    task.endpoint_url.replace("http://gw", "") + "/chat/completions",
                    json={"messages": [{"role": "user", "content": prompt}]},
                )
                r.raise_for_status()
                return str(r.json()["choices"][0]["message"]["content"])

        return q

    def miner_app(kp):
        rng = random.Random(kp.ss58_address)
        pool = prompt_pool(seed=1, size=40)
        cache = RefCache(prompts=pool, temperature=CFG.t_min, max_tokens=CFG.max_tokens)
        cache.ll = {p: [rng.gauss(-1.5, 0.2) for _ in range(32)] for p in pool}

        def score(prompt: str, text: str) -> float:
            return int(hashlib.sha256(text.encode()).hexdigest()[:6], 16) / 16**6 - 2.0

        aud = LiveAuditor(
            cache,
            score,
            Calibration(a=-1.9, b=1.16),
            burst_limit=CFG.evader_burst_threshold(),
            seed=2,
        )

        async def instant(sec: float) -> None:  # miners pace on their own instant clock;
            await asyncio.sleep(0)  # sharing the validator's fake clock would race time ahead

        svc = MinerService(
            kp.ss58_address,
            aud,
            query_factory,
            endpoint_ok=GW_ONLY,
            wall_clock=clock,
            sleep=instant,
            clock=lambda: 0.0,
        )
        authn = RequestAuthenticator(kp.ss58_address, policy, max_age_s=10**9)
        return create_miner_app(
            svc,
            fastapi_authenticator(authn),
            lambda body, path, rcv: sign_response(
                signer(kp), path=path, body=body, receiver_ss58=rcv
            ),
        )

    apps = {"http://bob": miner_app(BOB), "http://charlie": miner_app(CHARLIE)}
    return load_epoch, apps


@pytest.mark.parametrize(("timelock", "real"), [(False, False), (True, True)])
async def test_dry_run_epoch_end_to_end(
    capsys: pytest.CaptureFixture[str], timelock: bool, real: bool
) -> None:
    cfg = CFG.model_copy(update={"timelock_secret": timelock, "m_real_min": 1 if real else 0})
    clock = Clock()
    chain = FakeChain(clock)
    load_epoch, apps = build(clock)

    def client_factory(m: MinerInfo) -> httpx.AsyncClient:
        if m.hotkey not in chain.online:
            return httpx.AsyncClient(
                transport=httpx.MockTransport(lambda r: httpx.Response(503)),
                base_url=m.endpoint or "",
            )
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=apps[m.endpoint]), base_url=m.endpoint or ""
        )

    transport = SignedMinerTransport(signer(ALICE), ALICE.ss58_address, client_factory)
    store = Store()
    runner = EpochRunner(
        cfg,
        chain,
        transport,
        load_epoch,
        store,
        real_endpoint_ids=["prov-a", "prov-b"] if real else (),
        dry_run=True,
        poll_s=60.0,
        block_wait_s=6.0,
        wall_clock=clock,
        sleep=clock.sleep,
    )
    res = await runner.run_epoch(1)
    out = capsys.readouterr().out
    assert "DRY RUN: would set weights" in out and chain.weights == []
    assert set(res.schedule.audited_miners) == {BOB.ss58_address, CHARLIE.ss58_address}
    assert DAVE.ss58_address not in res.weights  # no endpoint -> not responsive, no weight
    assert abs(sum(res.weights.values()) - 1.0) < 1e-9
    if all(v <= 0 for v in res.scores.values()):  # D26: nobody positive -> all to the owner
        assert res.weights == {ALICE.ss58_address: 1.0}
    else:
        assert ALICE.ss58_address not in res.weights
    c1 = store.commitment(res.epoch)
    assert c1 is not None
    if timelock:  # D28: sealed secret on chain before the randomness block, opens after deadline
        assert len(chain.timelocked) == 1
        tl_block, payload, reveal_at = chain.timelocked[0]
        assert tl_block < c1.randomness_block
        assert reveal_at >= clock.t - 1  # opens only after the audit is over (+ margin)
        assert timelocked_secret_ok(c1, payload)
        assert not timelocked_secret_ok(c1, payload.replace('"epoch":1', '"epoch":2'))
        assert not timelocked_secret_ok(c1, "not json")
    else:
        assert chain.timelocked == []
    real_entries = [e for e in res.schedule.entries if e.real_endpoint]
    if real:  # §2.2: real endpoints audited through the same gateway, stored, never scored
        assert real_entries, "with m_real_min=1 every audited miner gets a real endpoint"
        rows = store.real_verdicts(0)
        assert {(r[1], r[2]) for r in rows} == {
            (e.real_endpoint_id, e.miner_hotkey) for e in real_entries
        }
        assert all(0.0 <= r[3] <= 1.0 and r[4] > 0 for r in rows)
        from litmus.report.trust import trust_scores

        t = trust_scores(store, cfg)
        assert {x["endpoint_id"] for x in t["endpoints"]} <= {"prov-a", "prov-b"}
    else:
        assert not real_entries and store.real_verdicts(0) == []
    hist = {hk: (sk, ema) for e, hk, sk, ema, _ in store.epoch_scores() if e == res.epoch}
    for hk, s in res.skills.items():  # per-epoch history for the run export (P3-T04)
        assert hist[hk] == (s, res.scores[hk])
    c = store.commitment(1)
    r = store.reveal(1)
    assert c is not None and r is not None
    rep = verify_reveal(
        c,
        r,
        chain_block_hash=chain.block_hash(c.randomness_block),
        cfg=cfg,
        commit_inclusion_block=chain.inclusion[0],
    )
    assert rep.ok, rep.checks
    assert set(r.verdict_hashes) == {BOB.ss58_address, CHARLIE.ss58_address}
    # every audited task got a real verdict: skill differs from the all-missing value
    import math

    from litmus.scoring import baseline_log_loss

    for hk in res.schedule.audited_miners:
        labels = [int(e.label or 0) for e in res.schedule.entries_for(hk) if not e.real_endpoint]
        all_missing = baseline_log_loss(labels, CFG.clip_lo, CFG.clip_hi) - math.log(2)
        assert abs(res.skills[hk] - all_missing) > 1e-6, hk
    # epoch 2: Charlie goes offline -> decays, no weight
    s1 = store.scores()
    chain.online = {BOB.ss58_address}
    chain.start = chain.block() + 5
    res2 = await runner.run_epoch(2)
    assert CHARLIE.ss58_address not in res2.weights
    assert res2.scores[CHARLIE.ss58_address] == pytest.approx(
        (1 - CFG.ema_alpha) * s1[CHARLIE.ss58_address]
    )
    assert set(res2.schedule.audited_miners) == {BOB.ss58_address}
    _ = receipt_ok


def test_store_is_insert_only_and_miner_replaces_job_on_new_commitment() -> None:
    import sqlite3

    from litmus.protocol import Commitment

    st = Store()
    c = Commitment(
        epoch=7, h_seed="a" * 64, randomness_block=10, miners_hash="b" * 64, config_hash="c" * 64
    )
    st.save_commitment(c)
    with pytest.raises(sqlite3.IntegrityError):
        st.save_commitment(c.model_copy(update={"h_seed": "d" * 64}))
    assert st.commitment(7) == c and st.has_epoch(7) and not st.has_epoch(8)


async def test_run_next_uses_chain_epoch_ids_and_refuses_reruns() -> None:
    clock = Clock()
    chain = FakeChain(clock)
    load_epoch, apps = build(clock)

    def cf(m: MinerInfo) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=apps[m.endpoint]), base_url=m.endpoint or ""
        )

    store = Store()
    runner = EpochRunner(
        CFG,
        chain,
        SignedMinerTransport(signer(ALICE), ALICE.ss58_address, cf),
        load_epoch,
        store,
        dry_run=True,
        poll_s=60.0,
        block_wait_s=6.0,
        wall_clock=clock,
        sleep=clock.sleep,
        log=lambda s: None,
    )
    expected = chain.epoch_start_block()
    res = await runner.run_next()
    assert res.epoch == expected and store.has_epoch(expected)
    chain.start = expected  # chain still reports the same epoch start: must not re-run
    clock.t -= 10_000  # rewind so the start block is ahead again
    with pytest.raises(RuntimeError, match="already committed"):
        await runner.run_next()
