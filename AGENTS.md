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
- `.github/workflows/build.yml` — GitHub Actions build + real uBO parse/diff verification; produces canonical artifacts and the committed `dist/` outputs.
- `dist/` — canonical build outputs committed in the repo (`filter.txt`, `report.json`). **Do not build/update `dist/` locally; update via GitHub Actions.** Local debug/provenance/verify outputs under `dist/` are ignored.

## Core invariants (do not break)

1. **Semantics first.** Never “optimize” by guessing. If a change may alter matching behavior, do not auto-apply it.
2. **Exact dedupe only by default.** Semantic redundancy removal is risky; keep it report-only unless proven safe with differential tests.
3. **Preserve structural directives.** `!#if`, `!#else`, `!#endif`, `!#include` must remain in order and in scope. Do not move rules across directive blocks.
4. **Deterministic builds.** Same inputs/config should produce stable output (ordering, formatting, report structure).
5. **Conservative normalization only.** Safe examples: trim/sort network options, lowercase hostname/domain labels only, normalize case-insensitive option tokens. Do **not** rewrite regexes, paths, query payloads, or opaque option values.
6. **Keep provenance/auditability.** Preserve source attribution (`origin_sources`) and useful report signals.

## Common commands

### Build / artifacts (GitHub Actions source of truth)

`dist/` is committed and should be updated by GitHub Actions (`.github/workflows/build.yml`), not local builds.

- Trigger a run (preferred): `gh workflow run "Build filter list"` (or use the GitHub UI / push a relevant change).
- Watch the run: `gh run list --workflow build.yml --limit 5` then `gh run watch <run-id>`.
- Download artifacts to inspect: `gh run download <run-id> -n wildfire-dist -D /tmp/wildfire-dist` (contains `filter.txt`, `report.json`, `ubo-verify/`).

Local build command is only for debugging when explicitly needed (do not commit local debug `dist/` changes unless intentionally updating canonical outputs from a trusted CI run):

```bash
# debug only (do not commit dist/)
python3 src/cli.py build -c sources.yaml -o dist/filter.txt -r dist/report.json --cache-dir .cache/wildfire
```

### Tests (Python)

```bash
uv run pytest
# or, if pytest is installed:
PYTHONPATH=src python3 -m pytest -q
```

If `pytest` is unavailable, run the test modules manually with `PYTHONPATH=src` and a small harness (see existing test style).

### Real uBO verification (GitHub Actions)

Real uBO verification runs in GitHub Actions as part of `Build filter list` (pinned `@gorhill/ubo-core`, parse/load + differential network-decision checks).

- Check result: `gh run view <run-id>` (or Actions UI). The workflow fails on verification/test failures.
- Analyze the report from artifacts:
  - `gh run download <run-id> -n wildfire-dist -D /tmp/wildfire-dist`
  - Inspect `/tmp/wildfire-dist/report.json` (counts, `analysis.*`, `rewrite.*`, `tokenization.*`, `verification.*`) and `/tmp/wildfire-dist/ubo-verify/` for verification outputs.
- When updating repo `dist/`, copy only canonical files from a successful CI artifact (`filter.txt`, `report.json`).

Notes:
- Verification uses pinned `@gorhill/ubo-core` (real uBO static network filtering engine, SNFE).
- Differential check compares merged output against cached baseline source bodies.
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
- `dist/filter.txt` and `dist/report.json` are canonical committed outputs updated from GitHub Actions. Other `dist/` contents (e.g. `ubo-verify/`, provenance) and `.cache/` are local/generated and ignored.

## Practical definition of “done” for risky changes

For parser/normalizer/dedupe/index/emit changes:
- Python tests pass locally (and in CI).
- GitHub Actions `Build filter list` run succeeds (build + uBO parse/load + diff verify).
- Download `wildfire-dist` artifact and analyze `report.json` (`verification.ok`/diff, counts, rewrite/tokenization/analysis signals) for regressions.
- Report/CLI output still makes the result auditable.
- No ad-hoc local `dist/` debug artifacts committed (only canonical `filter.txt`/`report.json` when intentionally updated from CI).
