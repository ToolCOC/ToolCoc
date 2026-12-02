#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
serial="${1:-emulator-5554}"

uv run gametool campaign-recall \
  --assets assets \
  --serial "$serial" \
  --output "$PWD/output/campaign_e2e" \
  --watch-battle \
  "${@:2}"
