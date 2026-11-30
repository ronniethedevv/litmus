"""Score every bank sample's mean log-likelihood under the claimed model (P1-T07).
Writes models/tmp/banks/loglik.json: {bank file stem: [score per sample, in order]}.
Run from the repo root after build_sample_banks.py."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from litmus.miner.engines.loglik import LoglikScorer

BANKS = Path(sys.argv[1] if len(sys.argv) > 1 else "models/tmp/banks")


def main() -> None:
    prompts = json.loads((BANKS / "prompts.json").read_text())
    scorer = LoglikScorer("models/qwen2.5-0.5b-instruct-q8_0.gguf", temperature=0.7)
    out: dict[str, list[float]] = {}
    prev = BANKS / "loglik.json"
    src_prev = Path("models/tmp/banks/loglik.json")
    if not prev.exists() and src_prev.exists():  # pilot dirs reuse the scored ref
        out["ref"] = json.loads(src_prev.read_text())["ref"]
    t0, n = time.time(), 0
    for f in sorted(BANKS.glob("*.json")):
        if f.name in ("prompts.json", "loglik.json") or f.stem in out:
            continue
        d = json.loads(f.read_text())
        out[f.stem] = [scorer.score(prompts[s["prompt_idx"]], s["tokens"]) for s in d["samples"]]
        n += len(d["samples"])
        print(f"{f.stem}: {n} scored, {n / (time.time() - t0):.1f}/s", flush=True)
    (BANKS / "loglik.json").write_text(json.dumps(out))
    print("done", flush=True)


if __name__ == "__main__":
    main()
