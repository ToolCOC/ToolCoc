#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
serial="${1:-emulator-5554}"
mode="${2:---forever}"

set --
if [[ "$mode" != "--once" ]]; then
  set -- --forever
fi

uv run --extra macos gametool run \
  --config config/fishing.yaml \
  --assets assets \
  --backend mac \
  --serial "$serial" \
  --output "$PWD/output/fishing_e2e" \
  "$@"
