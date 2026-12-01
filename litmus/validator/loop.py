"""Validator epoch loop (docs/03 data flow; P2-T03). Chain-free: the chain and the signed
miner transport are injected (litmus.chain provides the real implementations).

One epoch:
1. discover responsive miners (published endpoint + health check)
2. new secret; commit H_seed + miners_hash + config_hash on-chain before the randomness block
   (= epoch start + delta, D11/D20/D24)
3. wait for the randomness block; derive the schedule from HMAC(seed, block hash)
4. load the decoy farm + gateway for this schedule; send each audited miner its signed batch
5. poll signed verdicts until the deadline
6. score (D2/D3/D14), update EMAs (audited: skill; non-responsive: decay, D21), weights over
   responsive miners
7. reveal (with verdict receipts) and set weights, or print them in dry-run mode
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from litmus.config import LitmusConfig
from litmus.protocol import AuditBatch, AuditTask, EpochSchedule, Reveal, VerdictBatch
from litmus.scoring import probs_with_missing, raw_skill, update_scores, weights
from litmus.validator.assign import build_schedule
from litmus.validator.commit import EpochSecret, make_commitment, make_reveal, timelock_payload
from litmus.validator.store import Store


@dataclass(frozen=True)
class MinerInfo:
    uid: int
    hotkey: str
    endpoint: str | None  # "http://ip:port" from the chain, None if not published


class ChainView(Protocol):
    def block(self) -> int: ...
    def block_hash(self, block: int) -> str: ...
    def finalized_block(self) -> int: ...
    def epoch_start_block(self) -> int: ...
    def miners(self) -> list[MinerInfo]: ...
    def publish_commitment(self, data: str) -> int: ...  # returns the inclusion block
    def publish_timelocked(self, data: str, reveal_at_unix: float) -> int: ...  # D28
    def set_weights(self, weights: dict[str, float]) -> None: ...
    def owner_hotkey(self) -> str | None: ...  # D26 fallback recipient


class MinerTransport(Protocol):
    async def ping(self, miner: MinerInfo) -> bool: ...
    async def send_batch(self, miner: MinerInfo, batch: AuditBatch) -> bool: ...
    async def fetch_verdicts(self, miner: MinerInfo, epoch: int) -> VerdictBatch | None: ...


# Sets up the decoy farm + gateway for the schedule; returns each audited miner's tasks.
LoadEpoch = Callable[[EpochSchedule], Mapping[str, Sequence[AuditTask]]]


@dataclass
class EpochResult:
    epoch: int
    schedule: EpochSchedule
    reveal: Reveal
    skills: dict[str, float]
    scores: dict[str, float]
    weights: dict[str, float]


class EpochRunner:
    def __init__(
        self,
        cfg: LitmusConfig,
        chain: ChainView,
        transport: MinerTransport,
        load_epoch: LoadEpoch,
        store: Store,
        *,
        dry_run: bool = True,
        poll_s: float = 30.0,
        block_wait_s: float = 6.0,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        log: Callable[[str], None] = print,
        real_endpoint_ids: Sequence[str] = (),
    ) -> None:
        self.real_endpoint_ids = tuple(real_endpoint_ids)  # §2.2 pool (unscored)
        self.cfg, self.chain, self.transport = cfg, chain, transport
        self.load_epoch, self.store, self.dry_run = load_epoch, store, dry_run
        self.poll_s, self.block_wait_s = poll_s, block_wait_s
        self.wall_clock, self.sleep, self.log = wall_clock, sleep, log

    async def run_next(self) -> EpochResult:
        """Run the upcoming chain epoch; its id is the epoch's start block (Gate 2 C1), so ids
        are unique and survive validator restarts."""
        epoch = self.chain.epoch_start_block()
        if self.store.has_epoch(epoch):
            raise RuntimeError(f"epoch {epoch} already committed by this validator")
        return await self.run_epoch(epoch)

    async def run_epoch(self, epoch: int) -> EpochResult:
        cfg = self.cfg
        all_miners = await asyncio.to_thread(self.chain.miners)  # chain calls off the loop
        miners = [m for m in all_miners if m.endpoint]
        alive = await asyncio.gather(*(self.transport.ping(m) for m in miners))
        responsive = [m for m, ok in zip(miners, alive, strict=True) if ok]
        hotkeys = sorted(m.hotkey for m in responsive)
        secret = EpochSecret.new()
        commitment = make_commitment(epoch, secret, self.chain.epoch_start_block(), hotkeys, cfg)
        if self.chain.block() >= commitment.randomness_block:
            raise RuntimeError("too late to commit before the randomness block")
        if cfg.timelock_secret:  # D28: sealed secret first, opened by the chain after the deadline
            blocks_left = commitment.randomness_block - self.chain.block()
            reveal_at = (
                self.wall_clock()
                + blocks_left * self.block_wait_s
                + cfg.audit_deadline_s
                + cfg.timelock_margin_s
            )
            tl_block = await asyncio.to_thread(
                self.chain.publish_timelocked, timelock_payload(epoch, secret), reveal_at
            )
            if tl_block >= commitment.randomness_block:
                raise RuntimeError("timelocked secret landed at or after the randomness block")
        inclusion = await asyncio.to_thread(
            self.chain.publish_commitment, commitment.model_dump_json()
        )
        if inclusion >= commitment.randomness_block:
            raise RuntimeError("commitment landed at or after the randomness block")
        self.store.save_commitment(commitment)
        while self.chain.finalized_block() < commitment.randomness_block:  # no reorg risk
            await self.sleep(self.block_wait_s)
        block_hash = self.chain.block_hash(commitment.randomness_block)
        sched = build_schedule(
            epoch=epoch,
            seed=secret.seed,
            randomness_block=commitment.randomness_block,
            block_hash=block_hash,
            responsive_miners=hotkeys,
            cfg=cfg,
            real_endpoint_ids=self.real_endpoint_ids,
        )
        tasks = self.load_epoch(sched)
        by_hotkey = {m.hotkey: m for m in responsive}
        deadline = self.wall_clock() + cfg.audit_deadline_s
        audited = list(sched.audited_miners)
        acks = await asyncio.gather(  # concurrently: one slow miner can't delay the others
            *(
                self.transport.send_batch(
                    by_hotkey[hk],
                    AuditBatch(
                        epoch=epoch,
                        h_seed=commitment.h_seed,
                        deadline_unix=deadline,
                        tasks=tuple(tasks[hk]),
                    ),
                )
                for hk in audited
            )
        )
        sent = dict(zip(audited, acks, strict=True))
        got: dict[str, VerdictBatch] = {}
        while True:
            todo = [hk for hk in audited if sent[hk] and hk not in got]
            fetched = await asyncio.gather(
                *(self.transport.fetch_verdicts(by_hotkey[hk], epoch) for hk in todo)
            )
            for hk, vb in zip(todo, fetched, strict=True):
                if vb is not None and vb.epoch == epoch and vb.miner_hotkey == hk:
                    got[hk] = vb
            pending = [hk for hk in sched.audited_miners if sent[hk] and hk not in got]
            if not pending or self.wall_clock() >= deadline + self.poll_s:
                break
            await self.sleep(self.poll_s)
        skills = {}
        for hk in sched.audited_miners:
            entries = [e for e in sched.entries_for(hk) if not e.real_endpoint]
            reported = {v.token: v.p_substituted for v in got[hk].verdicts} if hk in got else {}
            probs = probs_with_missing([e.token for e in entries], reported, cfg.missing_p)
            skills[hk] = raw_skill(
                [int(e.label or 0) for e in entries], probs, cfg.clip_lo, cfg.clip_hi
            )
        known = {m.hotkey for m in await asyncio.to_thread(self.chain.miners)}
        # hotkeys that left the subnet are dropped: a re-registration starts at S = 0 (§5.2)
        prev = {h: s for h, s in self.store.scores().items() if h in known}
        offline = sorted(known - set(hotkeys))
        scores = update_scores(prev, skills, cfg.ema_alpha, nonresponsive=offline)
        for hk in hotkeys:
            scores.setdefault(hk, 0.0)
        owner = await asyncio.to_thread(self.chain.owner_hotkey)
        w = weights(scores, responsive=hotkeys, owner=owner)
        reveal = make_reveal(epoch, secret, sched, hotkeys, verdicts=list(got.values()))
        self.store.save_scores(scores)
        self.store.save_reveal(reveal, w)
        self.store.save_epoch_scores(epoch, skills, scores, w)
        real_rows = [  # §2.2/§7: verdicts on real endpoints feed the product, never the score
            (e.real_endpoint_id, hk, v.p_substituted, v.n_queries)
            for hk, vb in got.items()
            for v in vb.verdicts
            for e in sched.entries_for(hk)
            if e.real_endpoint and e.token == v.token and e.real_endpoint_id
        ]
        if real_rows:
            self.store.save_real_verdicts(epoch, real_rows)
        if self.dry_run:
            self.log("DRY RUN: would set weights " + json.dumps(w, sort_keys=True))
        else:
            await asyncio.to_thread(self.chain.set_weights, w)
        return EpochResult(epoch, sched, reveal, skills, scores, w)
