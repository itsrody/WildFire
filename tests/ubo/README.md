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

- `tests/ubo/corpus/requests.jsonl` is a versioned JSONL corpus.
- Each entry: `{"url","type","sourceUrl", "comment"?, "expect"?}` where `expect` is `block|allow|noop`.
- `eval_requests.mjs` records actual decision (`0=noop,1=block,2=allow`) and marks `expectOk` when `expect` is present.
- `diff_check.mjs` fails on baseline-vs-candidate decision diffs and on `expect` failures (candidate).
- Keep requests synthetic/minimal and non-sensitive; grow from real regressions.

## Semantic engine fixtures

`tests/ubo/fixtures/semantic.filters.txt` + `semantic.requests.jsonl` provide a small self-check corpus for engine semantics (block/allow/important/badfilter/domain/type/third-party) using the same differential harness.

```bash
node tests/ubo/diff_check.mjs --baseline tests/ubo/fixtures/semantic.filters.txt --candidate tests/ubo/fixtures/semantic.filters.txt --requests tests/ubo/fixtures/semantic.requests.jsonl --out dist/ubo-verify/semantic-diff.json
```

## CI

Workflow (`.github/workflows/build.yml`) installs pinned `@gorhill/ubo-core` (`npm ci` in `tests/ubo`) and runs:

```bash
python -m wildfire build -c sources.yaml -o dist/filter.txt -r dist/report.json --cache-dir .cache/wildfire --verify --verify-diff --verify-requests tests/ubo/corpus/requests.jsonl
```

## Current limitation

This harness validates **network-filter engine parsing/decisions** via SNFE (real uBO core engine). Cosmetic/scriptlet DOM behavior still needs DOM fixtures or a real-browser smoke test (Firefox + uBO).
