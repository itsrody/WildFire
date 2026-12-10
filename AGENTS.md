# AGENTS.md

Guidance for coding agents working in this repository.

## Project purpose

Wildfire builds an optimized, deduplicated, well-indexed **uBlock Origin (Firefox/MV2)** filter list from third-party sources.

**Goal:** produce one list composed from 3p lists that performs like a 1p list (single subscription, deterministic, low-overhead, safe dedupe/indexing, minimal redundancy/conflict).

Primary goals:
- correctness and semantic preservation
- deterministic output for the same inputs/config
- practical performance/quality improvements (safe, explainable)
- auditable provenance and reports

## Quick map

- `sources.yaml` — source manifest (id/name/url/kind/category/trust/enabled).
- `src/` — Python package source (mapped as `wildfire` via `pyproject.toml`; no `src/wildfire/` subpackage).
  - `src/cli.py` — CLI entry (`wildfire build ...`); also supports direct source execution.
  - `src/builder.py` — pipeline orchestration, report assembly, verification wiring.
  - `src/pipeline/fetch.py` — async fetch + on-disk cache (`.cache/wildfire/`).
  - `src/pipeline/parse.py` — parse ABP/uBO/hosts/domains; preserves `!#...` directives as structural rules.
  - `src/pipeline/classify.py` — rule type classification.
  - `src/pipeline/normalize.py` — conservative canonicalization for stable keys.
  - `src/pipeline/dedupe.py` — exact dedupe + provenance merge.
  - `src/pipeline/analyze.py` — conflicts/near-collisions/lint signals (report-only).
  - `src/pipeline/index.py` / `emit.py` — deterministic ordering/sectioned output + report JSON.
- `tests/` — Python tests (`test_parse_classify.py`, `test_golden_fixtures.py`, `test_cli_smoke.py`, fixtures).
- `tests/ubo/` — real uBO-engine verification harness (Node, pinned `@gorhill/ubo-core`).
- `.github/workflows/build.yml` — CI build + parse/diff verification.
- `dist/` — generated artifacts (ignored): `filter.txt`, `report.json`, optional provenance/verify outputs.

## Core invariants (do not break)

1. **Semantics first.** Never “optimize” by guessing. If a change may alter matching behavior, do not auto-apply it.
2. **Exact dedupe only by default.** Semantic redundancy removal is risky; keep it report-only unless proven safe with differential tests.
3. **Preserve structural directives.** `!#if`, `!#else`, `!#endif`, `!#include` must remain in order and in scope. Do not move rules across directive blocks.
4. **Deterministic builds.** Same inputs/config should produce stable output (ordering, formatting, report structure).
5. **Conservative normalization only.** Safe examples: trim/sort network options, lowercase hostname/domain labels only, normalize case-insensitive option tokens. Do **not** rewrite regexes, paths, query payloads, or opaque option values.
6. **Keep provenance/auditability.** Preserve source attribution (`origin_sources`) and useful report signals.

## Common commands

### Build

```bash
# from source (no install required)
python3 src/cli.py build -c sources.yaml -o dist/filter.txt -r dist/report.json --cache-dir .cache/wildfire
```

Optional:

```bash
# include per-kept-rule provenance artifact (can be large)
python3 src/cli.py build -c sources.yaml -o dist/filter.txt -r dist/report.json --cache-dir .cache/wildfire --provenance-out dist/provenance.jsonl
```

### Tests (Python)

```bash
uv run pytest
# or, if pytest is installed:
PYTHONPATH=src python3 -m pytest -q
```

If `pytest` is unavailable, run the test modules manually with `PYTHONPATH=src` and a small harness (see existing test style).

### Real uBO verification (important)

Install pinned engine once:

```bash
cd tests/ubo && npm ci
```

Run build + parse/load + differential decision check:

```bash
python3 src/cli.py build -c sources.yaml -o dist/filter.txt -r dist/report.json --cache-dir .cache/wildfire --verify --verify-diff --verify-requests tests/ubo/corpus/requests.jsonl
```

Notes:
- Verification uses pinned `@gorhill/ubo-core` (real uBO static network filtering engine).
- Differential check compares merged output against cached baseline source bodies (`--cache-dir`).
- The corpus is a safety net, not a proof of all behavior; grow it for any behavior-sensitive change.

## Change guidelines

### When changing parsing/classification/normalization
- Add/update golden fixtures in `tests/fixtures/` and tests.
- Keep unknown-handling explicit; do not silently drop unknown rules.
- Prefer preserving raw semantics over “cleaning” aggressively.

### When changing dedupe/indexing/emit
- Ensure directive blocks remain intact and order-safe.
- Confirm deterministic output.
- Check report counters (`parsed`, `unique_rules`, `duplicates_removed`, `directives_preserved`) for regressions.

### When changing verification
- Keep engine version pinned (`tests/ubo/package.json` + lockfile).
- Version corpus/fixtures in git.
- Treat differential decision diffs as failures unless intentionally explained and accepted.

## Known limitations

- Verification currently covers **network filter parse/load + network decision diffs** (SNFE). It does **not** fully verify cosmetic/scriptlet DOM behavior; that needs DOM fixtures or a real Firefox+uBO smoke test.
- Differential corpus should be expanded for redirects/modifiers/edge cases before stronger optimizations.
- `dist/` and `.cache/` are generated/local artifacts; do not commit them.

## Practical definition of “done” for risky changes

For parser/normalizer/dedupe/index/emit changes:
- Python tests pass.
- Build succeeds on `sources.yaml`.
- `--verify --verify-diff` passes (or you have an explicit, reviewed reason why not).
- Report/CLI output still makes the result auditable.
