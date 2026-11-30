"""Miner process: `python -m litmus.apps.miner`.

--strategy honest|naive_repeat|lazy   (the last two are demo baselines)
--engine fake|llama   fake: synthetic reference scores + hash scorer (plumbing smoke runs);
                      llama: --cache from scripts/build_ref_cache.py + local claimed model
--chain stub|<network>   stub: --validators lists the allowed validator signers and
                         --gateway-hosts the hosts their endpoints may be on; otherwise the
                         caller policy and each validator's allowed host (its axon IP) come
                         from the subnet's metagraph, refreshed every --refresh-s (Gate 2 M6)
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import random
from urllib.parse import urlsplit

import httpx
import uvicorn

from litmus.chain.auth import (
    CallerPolicy,
    RequestAuthenticator,
    fastapi_authenticator,
    sign_response,
)
from litmus.chain.keys import load_signer
from litmus.config import LitmusConfig
from litmus.miner.engines.calibrate import Calibration
from litmus.miner.engines.live import (
    LazyAuditor,
    LiveAuditor,
    NaiveRepeatAuditor,
    Query,
    ScoreText,
)
from litmus.miner.engines.prompts import prompt_pool
from litmus.miner.engines.ref_cache import RefCache
from litmus.miner.server import MinerService, create_miner_app
from litmus.protocol import AuditTask

CAL_PATH = os.path.join(
    os.path.dirname(__file__), "..", "miner", "engines", "calibration_default.json"
)


def _netuid(a: argparse.Namespace) -> int:
    """Gate 2 M7: never fall back to netuid 0 (root) on a real chain."""
    if a.netuid is None:
        raise SystemExit("--netuid is required with a real --chain")
    return int(a.netuid)


def endpoint_check(allowed: dict[str, set[str]]) -> object:
    """(validator, url) -> bool: http(s) only, and the host must be one the validator is
    allowed to send us to (Gate 2 M2: no fetching arbitrary URLs on a validator's behalf).
    ``allowed`` is updated in place by the refresh loop."""

    def ok(validator: str, url: str) -> bool:
        u = urlsplit(url)
        return u.scheme in ("http", "https") and (u.hostname or "") in allowed.get(validator, ())

    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signer", required=True, help="//DevName (stub/localnet) or wallet/hotkey")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8091)
    ap.add_argument("--strategy", choices=["honest", "naive_repeat", "lazy"], default="honest")
    ap.add_argument("--engine", choices=["fake", "llama"], default="llama")
    ap.add_argument("--cache", default="miner_cache.json")
    ap.add_argument("--model", default="models/qwen2.5-0.5b-instruct-q8_0.gguf")
    ap.add_argument("--chain", default="stub")
    ap.add_argument("--netuid", type=int, default=None)
    ap.add_argument("--validators", default="", help="stub chain: comma-separated signer specs")
    ap.add_argument(
        "--gateway-hosts", default="", help="stub chain: hosts validators' endpoints may use"
    )
    ap.add_argument("--refresh-s", type=float, default=300.0, help="metagraph refresh period")
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()
    cfg = LitmusConfig()
    signer, hotkey = load_signer(a.signer)
    allowed: dict[str, set[str]] = {}
    ch = None
    if a.chain == "stub":
        vals = {load_signer(v)[1] for v in a.validators.split(",") if v}
        policy = CallerPolicy.of(registered=vals | {hotkey}, validators=vals)
        hosts = {h.strip() for h in a.gateway_hosts.split(",") if h.strip()}
        allowed.update({v: hosts for v in vals})
    else:
        from litmus.chain.client import SubtensorChain

        ch = SubtensorChain(a.chain, _netuid(a))
        policy = _chain_policy(ch, allowed)
    cal = Calibration.load(CAL_PATH)
    if a.engine == "fake":
        rng = random.Random(a.seed)
        pool = prompt_pool(seed=rng.randrange(2**31), size=60)
        cache = RefCache(prompts=pool, temperature=cfg.t_min, max_tokens=cfg.max_tokens)
        cache.ll = {p: [rng.gauss(-1.5, 0.2) for _ in range(32)] for p in pool}

        def fake_score(prompt: str, text: str) -> float:
            return int(hashlib.sha256(f"{prompt}|{text}".encode()).hexdigest()[:6], 16) / 16**6 - 2

        score: ScoreText = fake_score

    else:
        from litmus.miner.engines.live import text_scorer
        from litmus.miner.engines.loglik import LoglikScorer

        cache = RefCache.load(a.cache)
        score = text_scorer(LoglikScorer(a.model, temperature=cfg.t_min))
    burst = cfg.evader_burst_threshold()
    auditor: object
    if a.strategy == "lazy":
        auditor = LazyAuditor()
    elif a.strategy == "naive_repeat":
        auditor = NaiveRepeatAuditor(cache, score, cal, burst_limit=burst, seed=a.seed)
    else:
        auditor = LiveAuditor(cache, score, cal, burst_limit=burst, seed=a.seed)

    def query_factory(task: AuditTask) -> Query:
        async def q(prompt: str) -> str:
            async with httpx.AsyncClient(timeout=120.0) as c:
                r = await c.post(
                    f"{task.endpoint_url}/chat/completions",
                    json={
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": cache.max_tokens,
                        "temperature": cache.temperature,
                    },
                )
                r.raise_for_status()
                return str(r.json()["choices"][0]["message"]["content"])

        return q

    service = MinerService(hotkey, auditor, query_factory, endpoint_ok=endpoint_check(allowed))  # type: ignore[arg-type]
    authn = RequestAuthenticator(hotkey, policy)
    app = create_miner_app(
        service,
        fastapi_authenticator(authn),
        lambda body, path, rcv: sign_response(signer, path=path, body=body, receiver_ss58=rcv),
    )
    print(f"miner {hotkey} ({a.strategy}, {a.engine}) on {a.host}:{a.port}", flush=True)
    asyncio.run(_serve(app, a, authn, ch, allowed))


def _chain_policy(ch: object, allowed: dict[str, set[str]]) -> CallerPolicy:
    """Registered hotkeys, validator permits, and each validator's axon host."""
    miners = ch.miners()  # type: ignore[attr-defined]
    permits = ch.validator_permits()  # type: ignore[attr-defined]
    hosts = {
        m.hotkey: {urlsplit(m.endpoint).hostname or ""}
        for m in miners
        if m.hotkey in permits and m.endpoint
    }
    allowed.clear()
    allowed.update(hosts)
    return CallerPolicy.of(registered={m.hotkey for m in miners}, validators=permits)


async def _serve(
    app: object,
    a: argparse.Namespace,
    authn: RequestAuthenticator,
    ch: object | None,
    allowed: dict[str, set[str]],
) -> None:
    server = uvicorn.Server(uvicorn.Config(app, host=a.host, port=a.port, log_level="warning"))  # type: ignore[arg-type]
    serve = asyncio.create_task(server.serve())
    while ch is not None and not serve.done():
        await asyncio.sleep(a.refresh_s)
        try:  # keep the old policy if the chain is briefly unreachable
            authn.update_policy(await asyncio.to_thread(_chain_policy, ch, allowed))
        except Exception as e:
            print(f"metagraph refresh failed: {e!r}", flush=True)
    await serve


if __name__ == "__main__":
    main()
