#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
serial="${1:-emulator-5554}"

uv run python -m gametool.campaign_cli \
  "$serial" \
  --output "$PWD/output/campaign_e2e" \
  "${@:2}"
