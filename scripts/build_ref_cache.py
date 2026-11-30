"""Build a miner's reference cache (D4, D19): run once, offline, before mining.

Generates ``--per-prompt`` samples per prompt from the local claimed model at the audit's
sampling settings (temperature = T_min, max_tokens = cap), scores each under the same model,
and saves the cache. Larger prompt pools make audits look more like ordinary traffic; the
budget B needs at least B prompts. Cost: prompts x per_prompt generations (about 1 per second
on 4 vCPU at 32 tokens).

  python scripts/build_ref_cache.py --prompts 120 --per-prompt 32 --out miner_cache.json
"""

from __future__ import annotations

import argparse
import secrets
import time

from litmus.config import LitmusConfig
from litmus.decoys.engine import LlamaEngine, Route
from litmus.miner.engines.loglik import LoglikScorer
from litmus.miner.engines.prompts import prompt_pool
from litmus.miner.engines.ref_cache import RefCache


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="models/qwen2.5-0.5b-instruct-q8_0.gguf")
    ap.add_argument("--prompts", type=int, default=120)
    ap.add_argument("--per-prompt", type=int, default=32)
    ap.add_argument("--seed", type=int, default=None, help="prompt-pool seed (default: random)")
    ap.add_argument("--out", default="miner_cache.json")
    a = ap.parse_args()
    cfg = LitmusConfig()
    pool = prompt_pool(seed=a.seed if a.seed is not None else secrets.randbits(32), size=a.prompts)
    eng = LlamaEngine({"honest": a.model}, work_dir="models/tmp", n_ctx=512)
    t0 = time.time()

    def generate(p: str) -> list[int]:
        c = eng.complete(
            Route("honest"),
            messages=[{"role": "user", "content": p}],
            prompt=None,
            max_tokens=cfg.max_tokens,
            temperature=cfg.t_min,
            top_p=1.0,
            seed=secrets.randbits(31),
        )
        return [
            int(t)
            for t in eng._llms["honest"].tokenize(c.text.encode(), add_bos=False, special=False)
        ][: cfg.max_tokens]

    cache = RefCache.build(
        pool, generate, a.per_prompt, temperature=cfg.t_min, max_tokens=cfg.max_tokens
    )
    print(f"generated {a.prompts * a.per_prompt} samples in {time.time() - t0:.0f}s", flush=True)
    scorer = LoglikScorer(a.model, temperature=cfg.t_min)
    cache.with_scores(scorer.score)
    cache.save(a.out)
    print("saved", a.out)


if __name__ == "__main__":
    main()
