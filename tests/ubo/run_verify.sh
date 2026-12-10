#!/usr/bin/env bash
set -euo pipefail

# P1 verification helper using pinned @gorhill/ubo-core engine (installed in tests/ubo).

CANDIDATE="dist/filter.txt"
BASELINE=""
REQUESTS="tests/ubo/corpus/requests.jsonl"
OUT_DIR="dist/ubo-verify"
UBO_MODULE="@gorhill/ubo-core"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --candidate) CANDIDATE="$2"; shift 2;;
    --baseline) BASELINE="$2"; shift 2;;
    --requests) REQUESTS="$2"; shift 2;;
    --out-dir) OUT_DIR="$2"; shift 2;;
    --ubo-module) UBO_MODULE="$2"; shift 2;;
    *) echo "Unknown arg: $1" >&2; exit 2;;
  esac
done

mkdir -p "$OUT_DIR"

echo "[1/2] Parse/load check"
node tests/ubo/parse_check.mjs --list "$CANDIDATE" --out "$OUT_DIR/parse.json" --ubo-module "$UBO_MODULE"

if [[ -n "$BASELINE" ]]; then
  echo "[2/2] Differential decision check"
  node tests/ubo/diff_check.mjs --baseline "$BASELINE" --candidate "$CANDIDATE" --requests "$REQUESTS" --out "$OUT_DIR/diff.json" --ubo-module "$UBO_MODULE"
else
  echo "[2/2] Differential decision check skipped (no --baseline provided)"
fi

echo "Verification artifacts: $OUT_DIR"
