"""Build the evader's benchmark-prompt list (docs/02 §2.3; D5, D23).

Pulls public benchmark prompts through the Hugging Face datasets-server rows API and stores
only SHA-256 hashes of the normalised text (whitespace collapsed, lower-cased), so the repo
doesn't redistribute benchmark content. Writes data/benchmark_hashes.txt (one hash per line)
and data/benchmark_sources.json (provenance and counts).

The MET (model-equality-testing) and sunblaze-ucb/llm-api-audit prompt sets named in the spec
couldn't be fetched (GitHub is blocked from the build environment); recorded as missing.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx

from litmus.decoys.evader import prompt_hash

API = "https://datasets-server.huggingface.co/rows"
SOURCES = [  # (label, dataset, config, split, field, max rows)
    ("gsm8k_test", "openai/gsm8k", "main", "test", "question", 500),
    ("mmlu_test", "cais/mmlu", "all", "test", "question", 500),
    ("humaneval", "openai/openai_humaneval", "openai_humaneval", "test", "prompt", 500),
    ("mt_bench", "HuggingFaceH4/mt_bench_prompts", "default", "train", "prompt", 500),
]


def fetch(
    client: httpx.Client, dataset: str, config: str, split: str, field: str, limit: int
) -> list[str]:
    out: list[str] = []
    while len(out) < limit:
        r = client.get(
            API,
            params={
                "dataset": dataset,
                "config": config,
                "split": split,
                "offset": len(out),
                "length": min(100, limit - len(out)),
            },
        )
        r.raise_for_status()
        rows = r.json().get("rows", [])
        if not rows:
            break
        for row in rows:
            v = row["row"].get(field)
            if isinstance(v, list):  # mt_bench: a list of turns
                out.extend(str(t) for t in v)
            elif v:
                out.append(str(v))
    return out[:limit]


def main() -> None:
    hashes: set[str] = set()
    report = {
        "date": dt.date.today().isoformat(),
        "normalisation": "collapse whitespace, strip, lower-case, then sha256",
        "sources": {},
        "missing": [
            "model-equality-testing prompt set (GitHub blocked)",
            "sunblaze-ucb/llm-api-audit prompt set (GitHub blocked)",
        ],
    }
    with httpx.Client(timeout=60) as client:
        for label, ds, cfg, split, field, limit in SOURCES:
            try:
                texts = fetch(client, ds, cfg, split, field, limit)
            except httpx.HTTPError as e:
                report["missing"].append(f"{label}: {e}")
                continue
            new = {prompt_hash(t) for t in texts}
            hashes |= new
            report["sources"][label] = {
                "dataset": ds,
                "config": cfg,
                "split": split,
                "field": field,
                "prompts": len(texts),
            }
            print(label, len(texts), flush=True)
        # AlpacaEval has no rows-API view (script dataset); read its raw JSON file instead.
        try:
            r = client.get(
                "https://huggingface.co/datasets/tatsu-lab/alpaca_eval/resolve/main/"
                "alpaca_eval.json",
                follow_redirects=True,
            )
            r.raise_for_status()
            texts = [str(x["instruction"]) for x in r.json()[:500]]
            hashes |= {prompt_hash(t) for t in texts}
            report["sources"]["alpaca_eval"] = {
                "dataset": "tatsu-lab/alpaca_eval",
                "file": "alpaca_eval.json",
                "field": "instruction",
                "prompts": len(texts),
            }
            print("alpaca_eval", len(texts), flush=True)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            report["missing"].append(f"alpaca_eval: {e}")
    Path("data").mkdir(exist_ok=True)
    Path("data/benchmark_hashes.txt").write_text("\n".join(sorted(hashes)) + "\n")
    report["unique_hashes"] = len(hashes)
    Path("data/benchmark_sources.json").write_text(json.dumps(report, indent=2))
    print("unique hashes:", len(hashes))


if __name__ == "__main__":
    main()
