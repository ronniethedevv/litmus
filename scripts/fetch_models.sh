#!/usr/bin/env bash
# Download the GGUF files Litmus needs into ./models (not committed).
# Usage: scripts/fetch_models.sh [--with-fp16] [--with-other-family]
#   default            claimed model: Qwen2.5-0.5B-Instruct Q8_0 (all roles need it)
#   --with-fp16        FP16 source, needed by the validator to build secret quant mixes (D1)
#   --with-other-family optional other-family substitute (validator only)
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${LITMUS_MODELS_DIR:-./models}"
mkdir -p "$DEST"
HF="https://huggingface.co"

fetch() {  # repo file expected_bytes
  local repo="$1" file="$2" size="$3" out="$DEST/$2"
  if [ -f "$out" ] && [ "$(stat -c %s "$out")" = "$size" ]; then
    echo "ok   $file (already present)"; return
  fi
  echo "get  $repo/$file"
  curl -fL --retry 4 --retry-delay 5 -C - -o "$out" "$HF/$repo/resolve/main/$file"
  local got; got="$(stat -c %s "$out")"
  if [ "$got" != "$size" ]; then echo "size mismatch for $file: $got != $size" >&2; exit 1; fi
  echo "ok   $file"
}

fetch Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-q8_0.gguf 675710816
for arg in "$@"; do
  case "$arg" in
    --with-fp16) fetch Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-fp16.gguf 1266425696 ;;
    --with-other-family) echo "other-family model not chosen yet (see PROGRESS.md open questions)" ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
