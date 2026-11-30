#!/usr/bin/env bash
# Claude Code cloud environment setup for Litmus.
# Keep it fast (under ~5 min): core + dev deps only. Models and bittensor are installed on demand.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  uv pip install -e ".[dev]"
else
  python3.12 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  python -m pip install --upgrade pip
  pip install -e ".[dev]"
fi
python --version

echo "Core env ready (source .venv/bin/activate). Optional extras:"
echo "  uv pip install -e '.[chain]'   # bittensor v11"
echo "  uv pip install --no-deps --index-url https://abetlen.github.io/llama-cpp-python/whl/cpu llama-cpp-python==0.3.38 && uv pip install -e '.[llm]'"
