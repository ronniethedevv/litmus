#!/usr/bin/env bash
# Litmus VPS install (P3-T01). Ubuntu 24.04, x86-64, CPU only. Safe to re-run.
#   bash scripts/deploy/install.sh            # everything, including the 1.9 GB model download
#   bash scripts/deploy/install.sh --no-models
#   bash scripts/deploy/install.sh --miner       # miner only: skips the validator's FP16 model
# Installs: system packages and NTP, uv, a Python 3.12 venv in .venv with Litmus + bittensor
# v11 + llama-cpp-python (prebuilt CPU wheel; only that one package comes from the wheel
# index), and the model files. Wallets: scripts/deploy/wallets.sh. Never mainnet keys.
set -euo pipefail
cd "$(dirname "$0")/../.."
LLAMA_VERSION=0.3.38
LLAMA_INDEX=https://abetlen.github.io/llama-cpp-python/whl/cpu
MODELS=1
FP16=--with-fp16
for arg in "$@"; do
  case "$arg" in
    --no-models) MODELS=0 ;;
    --miner) FP16="" ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"

step() { printf '\n== %s\n' "$*"; }

step "system packages"
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq git curl ca-certificates python3.12 python3.12-venv sqlite3 >/dev/null

step "clock sync (btauth/1 rejects requests more than 30 s off)"
$SUDO timedatectl set-ntp true 2>/dev/null || echo "warning: couldn't enable NTP; check 'timedatectl'"

step "uv"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  if ! curl -LsSf https://astral.sh/uv/install.sh | sh; then
    echo "uv installer failed (it downloads from GitHub); installing uv from PyPI instead"
    python3.12 -m venv "$HOME/.local/share/litmus-uv"
    "$HOME/.local/share/litmus-uv/bin/pip" install -q uv
    mkdir -p "$HOME/.local/bin"
    ln -sf "$HOME/.local/share/litmus-uv/bin/uv" "$HOME/.local/bin/uv"
  fi
fi
uv --version

step "Python environment (.venv)"
[ -d .venv ] || uv venv --python 3.12 .venv
# shellcheck disable=SC1091
source .venv/bin/activate
uv pip install -q --no-deps --index-url "$LLAMA_INDEX" "llama-cpp-python==$LLAMA_VERSION"
uv pip install -q -e ".[chain,llm]"
python - <<'PY'
import bittensor, llama_cpp, gguf
print(f"bittensor {bittensor.__version__}, llama-cpp-python {llama_cpp.__version__}, gguf ok")
PY
btcli --version

if [ "$MODELS" = 1 ]; then
  step "models (claimed model Q8_0 + FP16 for the validator's secret quant mixes)"
  bash scripts/fetch_models.sh $FP16
fi

step "done"
echo "Next: bash scripts/deploy/wallets.sh   (then follow scripts/deploy/README.md)"
