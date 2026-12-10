---
name: ubo-firefox-filter-optimization
description: Practical, performance-aware recommendations for building and optimizing filter lists for uBlock Origin on Firefox (MV2). Use when creating, merging, deduplicating, classifying, or reviewing uBO/ABP filter lists, choosing safe normalizations, or designing build/verification workflows for Firefox-focused lists.
---

# uBO Firefox Filter Optimization

Use this skill when working on Wildfire or any tool that produces filter lists for **uBlock Origin (uBO) on Firefox**.

This skill is based on official uBO docs (Static filter syntax, Filter performance, Dashboard/Filter lists) and is tuned for **safe optimization**: preserve semantics, improve determinism and performance.

## Scope / assumptions

- Target: **uBlock Origin on Firefox (MV2)**.
- Inputs may include ABP/uBO network filters, cosmetic filters, scriptlets, hosts/domains lists.
- Prefer correctness and reversibility over aggressive reduction.

## Core principles (non-negotiable)

1. **Do not guess semantics.** If a normalization may change behavior, skip it.
2. **Exact dedupe is safe; semantic pruning is risky.** Only prune redundancies you can prove.
3. **Deterministic output.** Same inputs/config => byte-identical output (stable ordering, stable formatting).
4. **Preserve provenance.** Track source list(s) for each kept rule in reports.
5. **Keep uBO-specific syntax intact.** Scriptlets (`##+js()`), procedural cosmetics (`#?#`, `:has()`, `:upward()`), HTML filters, `!#if` directives, `$removeparam`, `$redirect`, `$csp`, etc. must round-trip safely.

## Practical optimization patterns

### 1) Normalize only where safe
Safe normalizations (typical):
- Trim trailing whitespace; normalize line endings to `\n`.
- Normalize network option spacing/order (only when option semantics are order-independent).
- Convert hosts/domains entries to canonical ABP form: `||domain^`.
- Drop empty lines and duplicate comments from merged body (keep one generated header).

Avoid by default:
- Rewriting regex filters.
- Reordering options whose semantics may be positional or tool-specific.
- Merging/removing rules across different rule types (network vs cosmetic vs scriptlet).
- Removing exceptions (`@@`) unless you prove no behavior change.

### 2) Dedupe strategy
- **Primary (default):** exact dedupe on canonical key = `rule_type + normalized_text`.
- Keep first occurrence (stable) and append source provenance.
- Do not dedupe across different types.
- Treat comments/metadata separately; generate a canonical header instead of copying all source headers.

### 3) Classify before indexing
Classify rules into deterministic buckets:
- `network_block`, `network_allow` (exception)
- `cosmetic_element`, `cosmetic_scriptlet`/style-injection
- `comment/metadata` (usually excluded from merged body)
- `unknown/invalid` (kept in report; optionally emitted in a review section)

This enables stable ordering and useful stats.

### 4) Ordering/indexing for readability + stable diffs
Recommended section order:
1. Header (generated)
2. Network block
3. Network allow (exceptions)
4. Cosmetic element
5. Scriptlet/style injection
6. Unknown/invalid (review)

Within each section, sort by a stable key:
- Network: host/token (from `||host^` / pattern) then full canonical text.
- Cosmetic: domain scope then selector/scriptlet text.

Add section markers (`! ===== ... =====`) so large lists are navigable.

## uBO performance-aware authoring recommendations

When generating or suggesting rules, prefer patterns that are cheap for uBO to evaluate:

- **Prefer narrow, tokenizable network filters.** Hostname-anchored filters like `||example.com^` are ideal.
- **Add narrowing options when appropriate** (`$script,3p,domain=...`, etc.) to avoid unnecessary matching.
- **Avoid overly broad patterns** (`*`, vague substrings) unless intentionally global.
- **Be careful with regex/network regex-like filters**; keep them rare and specific.
- **`removeparam` caution:** broad `$removeparam` rules can be expensive and risky; scope tightly (domain/path/type) and prefer specific param names.
- **Cosmetic filters:** specific domain-scoped rules are cheaper/safer than broad generic ones. Procedural cosmetics (`:has()`, `:upward()`) should be used judiciously; prefer the smallest effective scope.
- **Exception hygiene:** avoid broad exceptions that disable large classes of blocking.

(For the tool itself: preserve these properties; do not “simplify” a specific rule into a broader one.)

## Firefox/uBO compatibility notes

- Keep `!#if` / `!#else` / `!#endif` directives intact and in-order; do not move them across unrelated sections.
- Do not emit unsupported/meaningless constructs (e.g., `document` exception semantics differ; `genericblock` is not supported as in ABP). Flag instead of “fixing”.
- Hosts entries imply blocking behavior in uBO; conversion to `||domain^` is acceptable, but be mindful this can trigger strict blocking for navigations.
- Preserve `$important`, `$badfilter`, `$redirect*`, `$removeparam`, `$csp`, `$permissions`, `$all` and other uBO options exactly unless you have a proven-safe canonicalization.

## Verification workflow (recommended for Wildfire)

1. **Build deterministically** from a pinned `sources.yaml`.
2. **Parse/load smoke test** against a pinned uBO engine build (no parser crashes; capture accepted/rejected counts).
3. **Differential test (critical for optimization):**
   - Baseline = original sources (or their combined evaluation)
   - Candidate = Wildfire output
   - Run same request corpus and DOM cosmetic fixtures
   - Fail on any decision diff (block/allow/redirect/modifier/cosmetic match where applicable)
4. **Real Firefox smoke test (nightly/release):** load produced list in real uBO, confirm list loads and known cases behave as expected.
5. **Report:** include source hashes/URLs, uBO commit used for verification, rule counts by type, dedupe counts, conflicts.

## When changing the Wildfire pipeline

- Add/adjust golden fixtures under `tests/fixtures/` for any syntax you touch.
- Prefer adding a conservative parser/classifier rule over guessing.
- If adding a new optimization, gate it behind config and default it OFF until differential tests pass.

## Quick checklist before emitting a list

- [ ] Header has title/version/homepage/expires/sources/count
- [ ] Output is deterministic (stable sort/format)
- [ ] No semantic-changing rewrites
- [ ] Dedupe is exact (or proven-safe) and provenance recorded
- [ ] Unknown/unsupported lines are reported (not silently mangled)
- [ ] `!#if` blocks preserved
- [ ] Exceptions (`@@`) preserved and visible in their own section
