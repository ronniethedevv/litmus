"""Validator process: `python -m litmus.apps.validator`.

Serves the gateway (miners' opaque endpoints) on --port, runs the decoy farm in-process
behind it, and runs epochs: commit -> derive schedule -> dispatch signed batches -> collect
signed verdicts -> score -> reveal -> set weights (or DRY RUN print).

  --chain stub|<network>   stub: --miners "//Miner1=http://miner1:8091,..." (dev keys)
  --engine fake|llama      fake: deterministic stand-in model (smoke runs)
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
import tempfile
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from litmus.chain.keys import load_signer
from litmus.chain.transport import SignedMinerTransport
from litmus.config import LitmusConfig
from litmus.decoys.engine import FakeEngine
from litmus.decoys.evader import load_benchmark_hashes
from litmus.decoys.server import DecoyFarm, create_decoy_app
from litmus.gateway.real import load_real_endpoints
from litmus.gateway.router import (
    Gateway,
    GatewayConfig,
    Route,
    Upstream,
    create_gateway_app,
    mint_token,
)
from litmus.protocol import AuditTask, EpochSchedule
from litmus.report.trust import trust_scores
from litmus.validator.loop import EpochRunner, MinerInfo
from litmus.validator.store import Store
from litmus.validator.stub_chain import StubChain


def parse_miners(spec: str) -> list[MinerInfo]:
    out = []
    for i, item in enumerate(x for x in spec.split(",") if x):
        signer_spec, _, url = item.partition("=")
        out.append(MinerInfo(uid=i + 1, hotkey=load_signer(signer_spec)[1], endpoint=url))
    return out


async def amain(a: argparse.Namespace) -> None:
    cfg = LitmusConfig()
    signer, hotkey = load_signer(a.signer)
    bench = load_benchmark_hashes(cfg.benchmark_hashes_path)
    gw = Gateway(
        cfg=GatewayConfig(
            claimed_model=cfg.claimed_model,
            t_min=cfg.t_min,
            max_tokens_cap=cfg.max_tokens,
            max_prompt_tokens=cfg.max_prompt_tokens,
        ),
        count_tokens=_counter(a),
        decoy_client=httpx.AsyncClient(),
        real_client=httpx.AsyncClient(timeout=cfg.upstream_timeout_s),
    )
    work = Path(a.work_dir or tempfile.mkdtemp(prefix="litmus-"))

    def engine_for(sched: EpochSchedule) -> Any:
        if a.engine == "fake":
            return FakeEngine()
        from litmus.decoys.engine import LlamaEngine
        from litmus.decoys.substitutes import build_quant_mix

        mix = work / f"mix_{sched.epoch}.gguf"
        build_quant_mix(
            str(Path(a.models_dir) / "qwen2.5-0.5b-instruct-fp16.gguf"),
            str(mix),
            sched.quant_mix_rules,
            base=sched.quant_mix_base,
        )
        return LlamaEngine(
            {
                "honest": str(Path(a.models_dir) / "qwen2.5-0.5b-instruct-q8_0.gguf"),
                "quantmix": str(mix),
            },
            work_dir=work,
            flash_attn=sched.honest_flash_attn,
        )

    real_eps = load_real_endpoints(cfg.real_endpoints_path)  # §2.2, unscored
    real_by_id = {e.id: e for e in real_eps}
    if real_eps:
        print(f"real endpoints (unscored): {', '.join(real_by_id)}", flush=True)

    def load_epoch(sched: EpochSchedule) -> dict[str, list[AuditTask]]:
        farm = DecoyFarm(
            engine_for(sched),
            claimed_model=cfg.claimed_model,
            max_tokens_cap=cfg.max_tokens,
            lora_rank=cfg.lora_rank,
            perturbed_b_stds=cfg.perturbed_b_stds,
            quantized_b_std=cfg.quantized_lora_b_std,
            benchmark_hashes=bench,
            latency_headroom=cfg.latency_headroom,
            evader_burst_window_s=cfg.evader_burst_window_s,
        )
        farm.load_epoch(
            sched,
            evader=(
                sched.evader_repeat_r,
                float(sched.evader_window_s),
                cfg.evader_burst_threshold(sched.evader_burst_factor),
            ),
        )
        gw.decoy_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_decoy_app(farm)),
            base_url="http://farm",
            timeout=600.0,
        )
        routes: dict[str, Route] = {}
        tasks: dict[str, list[AuditTask]] = {}
        for e in sched.entries:
            pub = mint_token()
            if e.real_endpoint:  # §2.2: same gateway, same budget, unscored
                ep = real_by_id[e.real_endpoint_id or ""]
                up = Upstream("real", ep.base_url, ep.model, ep.api_key_env, ep.extra_body)
            else:
                up = Upstream("decoy", e.token)
            routes[pub] = Route(e.miner_hotkey, up, cfg.budget_b)
            tasks.setdefault(e.miner_hotkey, []).append(
                AuditTask(
                    token=e.token,
                    endpoint_url=f"{a.public_url}/e/{pub}/v1",
                    claimed_model=cfg.claimed_model,
                    budget_b=cfg.budget_b,
                    max_tokens=cfg.max_tokens,
                )
            )
        gw.load_epoch(routes)
        for ts in tasks.values():  # position must not tell decoys from real endpoints
            secrets.SystemRandom().shuffle(ts)
        return tasks

    if a.chain == "stub":
        chain: Any = StubChain(parse_miners(a.miners), block_s=a.block_s, owner=hotkey)
    else:
        from litmus.chain.client import SubtensorChain

        chain = SubtensorChain(a.chain, _netuid(a), signer)
    store = Store(a.db)
    real_models = {e.id: e.model for e in real_eps}
    runner = EpochRunner(
        cfg,
        chain,
        SignedMinerTransport(signer, hotkey),
        load_epoch,
        store,
        real_endpoint_ids=[e.id for e in real_eps],
        dry_run=not a.set_weights,
        poll_s=a.poll_s,
        block_wait_s=a.block_s,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            create_gateway_app(gw, store, lambda: trust_scores(store, cfg, real_models)),
            host=a.host,
            port=a.port,
            log_level="warning",
        )
    )
    serve = asyncio.create_task(server.serve())
    print(f"validator {hotkey}: gateway on {a.host}:{a.port} ({a.public_url})", flush=True)
    await asyncio.sleep(1.0)
    done = 0
    while a.epochs <= 0 or done < a.epochs:  # --epochs 0: run until stopped
        try:
            res = await runner.run_next()
        except Exception as e:  # Gate 2 M8: one bad epoch mustn't kill the validator
            print(f"epoch failed: {e!r}; retrying at the next epoch", flush=True)
            await asyncio.sleep(a.block_s * 10)
            continue
        print(
            f"epoch {res.epoch} done: audited {len(res.schedule.audited_miners)}, skills "
            + ", ".join(f"{h[:8]}={s:+.3f}" for h, s in res.skills.items()),
            flush=True,
        )
        done += 1
    server.should_exit = True
    await serve


def _counter(a: argparse.Namespace) -> Any:
    if a.engine == "llama":
        from litmus.gateway.tokens import claimed_tokenizer

        return claimed_tokenizer(str(Path(a.models_dir) / "qwen2.5-0.5b-instruct-q8_0.gguf"))
    return lambda s: len(s.split())


def _netuid(a: argparse.Namespace) -> int:
    """Gate 2 M7: never fall back to netuid 0 (root) on a real chain."""
    if a.netuid is None:
        raise SystemExit("--netuid is required with a real --chain")
    return int(a.netuid)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signer", required=True)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--public-url", required=True, help="how miners reach this gateway")
    ap.add_argument("--chain", default="stub")
    ap.add_argument("--netuid", type=int, default=None)
    ap.add_argument("--miners", default="", help="stub chain: //Name=http://host:port,...")
    ap.add_argument("--engine", choices=["fake", "llama"], default="llama")
    ap.add_argument("--models-dir", default="models")
    ap.add_argument("--work-dir", default=None)
    ap.add_argument("--db", default="validator.sqlite")
    ap.add_argument("--epochs", type=int, default=1, help="0 = run until stopped")
    ap.add_argument("--block-s", type=float, default=12.0)
    ap.add_argument("--poll-s", type=float, default=30.0)
    ap.add_argument("--set-weights", action="store_true", help="default is a dry run")
    asyncio.run(amain(ap.parse_args()))


if __name__ == "__main__":
    main()
