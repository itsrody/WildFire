# uBlock Origin verification harness (P1)

This harness verifies Wildfire output against a **pinned uBlock Origin checkout** (real uBO engine code), not a mock.

## What it checks

1. **Parse/load check** (`parse_check.mjs`)
   - Loads `dist/filter.txt` into uBO's `StaticNetFilteringEngine` (`src/js/static-net-filtering.js` from the pinned checkout).
   - Fails on import/load/compile errors.
   - Writes a JSON report (line count + engine result payload).

2. **Differential network-decision check** (`diff_check.mjs`)
   - Compares decisions for a request corpus between:
     - **baseline**: original source lists (comma-separated file list)
     - **candidate**: Wildfire merged output
   - Fails if any request decision differs.
   - Writes a JSON diff report.

> Note: this is the core safety gate for "optimized/deduped" lists (semantic no-regression), per the uBO skill guidance.

## Requirements

- Node.js (tested with Node 20+; repo dev machine has Node 26)
- A pinned local checkout of `uBlockOrigin/uBlock` (or `gorhill/uBlock`) at a known commit/tag

## Setup (pin uBO)

```bash
# example (choose a commit/tag and record it in your release notes/report)
git clone https://github.com/gorhill/uBlock.git tests/ubo/vendor/uBlock
cd tests/ubo/vendor/uBlock
# git checkout <PINNED_COMMIT_OR_TAG>
```

## Usage

Parse/load only:

```bash
node tests/ubo/parse_check.mjs --ubo tests/ubo/vendor/uBlock --list dist/filter.txt --out dist/ubo-verify/parse.json
```

Parse + differential check:

```bash
tests/ubo/run_verify.sh \
  --ubo tests/ubo/vendor/uBlock \
  --candidate dist/filter.txt \
  --baseline ".cache/wildfire/<a>.body.txt,.cache/wildfire/<b>.body.txt" \
  --requests tests/ubo/corpus/requests.jsonl \
  --out-dir dist/ubo-verify
```

## Corpus

- `tests/ubo/corpus/requests.jsonl` contains a tiny synthetic seed corpus.
- Grow it from real regressions and representative traffic samples (versioned).
- Keep requests minimal and non-sensitive.

## CI recommendation

- CI gate (fast): Wildfire build + `parse_check.mjs` + small differential corpus.
- Nightly/release: larger corpus + real Firefox smoke test (load list in uBO and verify known cases).

## Current limitation

This harness validates **network-filter engine parsing/decisions** via SNFE. Cosmetic/scriptlet DOM behavior still needs DOM fixtures or a real-browser smoke test (see skill). The API surface can vary across uBO versions; pin the uBO commit and adjust the adapter if needed.
