# Wildfire

Wildfire builds an optimized, deduplicated, well-indexed filter list for **uBlock Origin** by fetching, analyzing, classifying, and merging third-party filter sources.

## Goal

Build one uBlock Origin list composed from multiple 3p lists, but make it perform like a 1p list: a single deterministic subscription with safe dedupe/indexing, minimal redundancy/conflicts, and auditable quality.

## Status

Early MVP scaffold:
- config-driven source manifest (`sources.yaml`)
- async fetch with on-disk cache (ETag / Last-Modified)
- parse + normalize + classify (ABP/uBO network & cosmetic basics, hosts, domains)
- exact dedupe with provenance
- deterministic indexed output + JSON report
- CLI

## Quick start

```bash
# with uv
uv venv
uv pip install -e '.[dev]'
```

Canonical built outputs are committed in `dist/` (`filter.txt`, `report.json`) and are updated via GitHub Actions (`Build filter list`), not local builds.

```bash
# debug only (do not commit local dist debug outputs)
uv run wildfire build --config sources.yaml --out dist/filter.txt --report dist/report.json
```

## Config

See `sources.yaml` for the source manifest format.

## Development

```bash
uv run pytest
uv run ruff check src tests
```

## Notes

- Correctness over aggression: normalization/dedupe only when semantics are preserved.
- Builds are deterministic for the same inputs/config.
- Real uBlock Origin verification harness is planned under `tests/ubo/` (parse/load + differential decision tests against a pinned uBO commit).
