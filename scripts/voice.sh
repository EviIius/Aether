#!/bin/sh
# Aether's best voices and the ears of its conversations, on this Mac: their program in an
# environment of its own, and the two models beside it (10 GB), just as they were when Aether was
# tried with them. Running it again repairs what's missing and fetches nothing twice.
#
#   make voice                  get them
#   make voice ARGS=--remove    take them away
#
# Breeze TTS 2, the voice, may only be used privately, not to earn money with.
set -eu
cd "$(dirname "$0")/.."
. scripts/tool-env.sh
PLACE="${AETHER_VOICE_HOME:-$HOME/.local/share/workbench/voice}"

if [ "${1:-}" = "--remove" ]; then
  rm -rf "$PLACE/venv" "$PLACE/voices" "$PLACE/logs" "$PLACE/test" \
    "$PLACE/Breeze-TTS-2-mlx" "$PLACE/Qwen3-ASR-1.7B-8bit"
  echo "The best voices and the ears are gone. The quick voices stay in Ollama."
  exit 0
fi
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "They need a Mac with an Apple chip."; exit 1; }

mkdir -p "$PLACE/logs"
chmod 700 "$PLACE"
echo "Their program..."
UV_PROJECT_ENVIRONMENT="$PLACE/venv" uv sync --project server/voice --frozen --quiet

get() { # its place on Hugging Face, and the version that was tried
  name="${1#*/}"
  echo "$name..."
  "$PLACE/venv/bin/hf" download "$1" --revision "$2" --local-dir "$PLACE/$name" \
    > "$PLACE/logs/download.log" 2>&1 || { tail -5 "$PLACE/logs/download.log"; exit 1; }
}
get mlx-community/Breeze-TTS-2-mlx 3c8829fb7fd335818f085cd2ef49b4100c0e46c8
get mlx-community/Qwen3-ASR-1.7B-8bit a8379a2e2f9e313c9292cdf1af4055ab56d50d55
echo "They're here: $(du -sh "$PLACE" | cut -f1) in $PLACE"
