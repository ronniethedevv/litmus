"""Score every bank sample with (mean log-likelihood, mean log-rank) under the claimed model
(D18). Resumable. Writes <banks>/scores.json: {stem: {"ll": [...], "lr": [...]}}."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from litmus.miner.engines.loglik import LoglikScorer


def main() -> None:
    banks = Path(sys.argv[1] if len(sys.argv) > 1 else "models/tmp/banks_full")
    path = banks / "scores.json"
    out: dict[str, dict[str, list[float]]] = json.loads(path.read_text()) if path.exists() else {}
    prompts = json.loads((banks / "prompts.json").read_text())
    scorer = LoglikScorer("models/qwen2.5-0.5b-instruct-q8_0.gguf", temperature=0.7)
    t0, n = time.time(), 0
    for f in sorted(banks.glob("*.json")):
        if f.name in ("prompts.json", "loglik.json", "scores.json") or f.stem in out:
            continue
        d = json.loads(f.read_text())
        ll, lr = [], []
        for s in d["samples"]:
            a, b = scorer.scores(prompts[s["prompt_idx"]], s["tokens"])
            ll.append(a)
            lr.append(b)
        out[f.stem] = {"ll": ll, "lr": lr}
        path.write_text(json.dumps(out))
        n += len(ll)
        print(f"{f.stem}: {n} scored, {n / (time.time() - t0):.1f}/s", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
