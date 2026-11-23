#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
serial="${1:-emulator-5554}"

uv run gametool run \
  --config config/cozy_farm.yaml \
  --assets assets \
  --serial "$serial" \
  --output output/cozy_e2e
