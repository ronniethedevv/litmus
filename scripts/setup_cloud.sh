#!/usr/bin/env bash
# Claude Code cloud environment setup for Litmus.
# Keep it fast (under ~5 min): core + dev deps only. Models and bittensor are installed on demand.
set -euo pipefail

python3 --version
if command -v uv >/dev/null 2>&1; then
  uv venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  if [ -f pyproject.toml ]; then uv pip install -e ".[dev]"; fi
else
  python3 -m venv .venv
  # shellcheck disable=SC1091
  source .venv/bin/activate
  python -m pip install --upgrade pip
  if [ -f pyproject.toml ]; then pip install -e ".[dev]"; fi
fi

echo "Core env ready. Optional extras:"
echo "  pip install -e '.[chain]'   # bittensor v11"
echo "  pip install -e '.[llm]' --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu"
