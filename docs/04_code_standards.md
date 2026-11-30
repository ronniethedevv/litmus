# 04 — Code standards

- **Language:** Python 3.12 (pinned via `uv`), fully type-hinted. Pydantic v2 for every wire format.
- **Packaging:** `pyproject.toml`, with extras `[dev]`, `[chain]` (bittensor>=11,<12) and `[llm]` (llama-cpp-python, huggingface_hub). The core install must not pull in `bittensor` or `llama-cpp-python`.
- **HTTP:** FastAPI + uvicorn for servers, httpx (async) for clients. Every outbound call has a timeout.
- **Lint and tests:** `ruff` (format + check), `pytest`, `pytest-asyncio`, `pytest-cov`; `mypy --strict` on `litmus/scoring` and `litmus/protocol` at minimum.
- **Determinism:** every random choice takes a `seed` (epoch-derived). Simulations are reproducible from `(seed, config)`, and both are stored with the results.
- **Scoring code is pure:** no I/O and no global state in `litmus/scoring`. 100% branch coverage there. The spec §5.3 worked example is a test.
- **Config:** a single `litmus/config.py` (pydantic-settings, env prefix `LITMUS_`). No magic numbers anywhere else.
- **Logging:** stdlib `logging` with JSON formatting on servers. Never log prompts containing secrets, or wallet details.
- **Errors:** fail closed. A miner that can't verify a signature returns 401 and does no work.
- **Results:** every script that produces a number for the docs writes to `results/<date>_<name>.{csv,json,png}` together with the config it used.
- **Git:** one task ID per commit where possible. Never commit `models/`, `.env`, wallets or `results/tmp/`.
