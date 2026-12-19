#!/usr/bin/env bash
# Usage: scripts/storage_footprint.sh [output.md]
# Runs the scenario suite's standard lifecycle and writes a markdown report of the ledger
# entries each entry point writes (default: target/storage-footprint.md). Diff it against the
# base branch's report to review storage footprint changes in a PR.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-target/storage-footprint.md}"
mkdir -p "$(dirname "$OUT")"
cargo run --quiet -p scenarios --bin storage_footprint -- "$OUT"
echo "wrote $OUT"
