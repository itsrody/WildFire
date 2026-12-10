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
- Goal for Wildfire: compose 3p lists into one list that behaves/performs like a 1p list (single deterministic subscription, safe dedupe/indexing, minimal redundancy/conflict).
- Prefer correctness and reversibility over aggressive reduction.

## Core principles (non-negotiable)

1. **Do not guess semantics.** If a normalization may change behavior, skip it.
2. **Exact dedupe is safe; semantic pruning is risky.** Only prune redundancies you can prove (differential tests).
3. **Deterministic output.** Same inputs/config => byte-identical output (stable ordering, stable formatting).
4. **Preserve provenance.** Track source list(s) for each kept rule in reports.
5. **Preserve structure/syntax.** Keep `!#if/!#else/!#endif/!#include` blocks intact and in order; do not move rules across directive blocks.
6. **Keep uBO-specific syntax intact.** Scriptlets (`##+js()`), procedural cosmetics (`#?#`, `#@?#`), HTML filters, `$removeparam`, `$redirect*`, `$csp`, `$permissions`, `$replace`, `$uritransform`, `$urlskip`, etc. must round-trip safely.

## Syntax compatibility (what Wildfire should support)

Support means: parse/classify safely, preserve semantics, normalize only when proven-safe, and report unknown/unsupported forms.

| Family | Examples | uBO/Firefox compatibility | Wildfire handling |
|---|---|---|---|
| ABP/uBO network filters | `||example.com^`, `@@||example.com^$script,domain=site.example`, `/ads.*\.js$/` | Native (uBO supports ABP subset + uBO extensions) | Keep as canonical network rule; normalize only safe option/token casing/order. |
| Wildcard/pattern network filters | `*`, `^`, `||`, `|`, `|https://`, `^$image` | Native, but broad patterns can be costly | Preserve pattern text; never rewrite `*`/`^`/anchors/regex bodies. |
| Hosts files | `0.0.0.0 ads.example.com`, `127.0.0.1 tracker.example` | uBO parses hosts-like entries; equivalent to hostname block | Convert to canonical `||ads.example.com^` (stable, auditable). Watch navigation strict-blocking implications. |
| Domains/blocklists (plain domain) | `ads.example.com` | Ambiguous in ABP syntax; uBO may treat as hostname-like in hosts mode contexts | Only convert when source kind is explicitly domains/hosts; emit as `||ads.example.com^`. Do not guess for unknown ABP lines. |
| Cosmetic element filters | `example.com##.ad`, `##.ad` | Native | Preserve selector; keep domain scoping; report generic cosmetics as perf lint. |
| Cosmetic exceptions / extended cosmetics | `example.com#@#.ad`, `example.com#?#div:has(.ad)` | Native (uBO extended syntax) | Preserve exactly; classify as cosmetic; never "simplify" procedural selectors. |
| Scriptlet / HTML / style-injection filters | `example.com##+js(...)`, `example.com##^script:has-text(...)`, `example.com#$#body { overflow: auto !important; }` | Native (uBO-specific/extended) | Preserve exactly (opaque body/args). |
| AdGuard rules (compatible subset) | `!#if`, many `$domain/$denyallow/$redirect/$removeparam` forms, some cosmetic/scriptlet forms | Partially compatible; uBO supports many AG cases but not all tokens/modifiers | Preserve as-is by default. Only canonicalize tokens proven equivalent in uBO. Keep unsupported/unknown tokens visible in report. |
| Preprocessor directives | `!#if`, `!#else`, `!#endif`, `!#include` | uBO supports (with supported tokens/conditions) | **Never move/dedupe/reorder**; treat as structural boundaries. |
| Comments/metadata | `! Title:`, `! Homepage:` | Ignored by engine | Keep source provenance in report; emit one canonical generated header. |

### Compatibility cautions (important)

- **ABP `document` exception** is not a normal "disable on page" exception in uBO the same way as ABP; do not synthesize it. Flag/report.
- **`genericblock` is not supported by uBO** (ABP concept). Preserve only if present in source but flag as unsupported/risky.
- **`elemhide`** exists in uBO (alias behavior evolved); preserve as-is. Do not rewrite to `generichide` unless explicitly intended and tested.
- **Hosts/domains conversion** to `||domain^` is safe for domain-block intent, but can affect navigation blocking (strict blocking). This is expected; keep deterministic.
- **AdGuard-specific modifiers/tokens**: preserve unknown ones; do not drop. Some are ignored by uBO, some are equivalent, some differ.
- **Regex filters** (`/regex/`, `/.../$options`): preserve exactly; never normalize internals.

## Fastest / practical uBO syntax formula (by rule type)

"Fastest" here means: cheapest to evaluate, easiest to index/match, and least likely to cause broad side effects in uBO static filtering. Prefer the top formula when semantics allow.

| Rule type | Fastest/practical formula (preferred) | Why | Avoid / caution |
|---|---|---|---|
| Domain/subdomain block (network) | `||example.com^` | Hostname-anchored, tokenizable, very cheap | Broad plain substrings like `ads` or `example.com*` without anchors. |
| Exact host + path block | `||ads.example.com/path/to/file.js^$script,3p` | Narrow scope reduces match attempts/false positives | Unscoped broad path patterns; regex for simple literals. |
| Exception (allow) | `@@||example.com/allowed.js^$script,1p,domain=site.example` | Narrow exception, minimal collateral unblock | Broad `@@||example.com^` unless truly required. |
| Type-scoped block | `||tracker.example^$image,3p` | Limits evaluation to relevant request types | Missing type/domain scoping when rule is known to be specific. |
| Third-party only block | `||tracker.example^$3p` | Skips first-party hits early | Using `3p` when first-party blocking is intended. |
| First-party only block | `||example.com^$1p` | Clear scope, avoids third-party noise | `$domain=` workarounds when `1p` expresses intent. |
| Redirect/neuter (network) | `||example.com/ads.js^$script,3p,redirect=noopjs` | Explicit, bounded, engine-native | Broad redirect rules without type/domain; unnecessary redirects. |
| Remove URL param | `||example.com^$removeparam=utm_source` (or exact `utm_*` only when proven) | Specific param is cheap/safe | Bare `$removeparam` on broad patterns (expensive/risky). |
| CSP injection/modifier | `||example.com^$csp=... ,domain=site.example` (tight scope) | Scoped to needed pages | Global/broad CSP rules unless required. |
| Header-based rule (uBO) | `||example.com^$header=...` (specific) | Narrow and explicit | Overbroad header matches. |
| Cosmetic element hide (specific) | `example.com,other.example##.ad-banner` | Domain-scoped cosmetic is faster/safer | Generic `##.ad-banner` unless truly global. |
| Cosmetic exception | `example.com#@#.ad-banner` | Minimal scope override | Broad/global cosmetic exceptions. |
| Procedural cosmetic (only when needed) | `example.com#?#.card:has(.sponsored-label)` | Expressive when simple selector fails | Procedural selectors for cases solvable by plain CSS selector. |
| Scriptlet injection | `example.com##+js(abort-on-property-read, adConfig)` | Precise mitigation for script-driven issues | Generic scriptlet injection on many sites without need. |
| HTML filter | `example.com##^script:has-text(adsbygoogle)` | Useful pre-DOM/script cases on supported platforms | Using when network/cosmetic/scriptlet rule is simpler and sufficient. |
| Hosts entry (input format) | `0.0.0.0 ads.example.com` -> normalize to `||ads.example.com^` | Canonical internal form, deterministic dedupe | Keeping mixed hosts/domains representations in merged output. |
| Domains list entry (input format) | `ads.example.com` (domains list) -> `||ads.example.com^` | Canonical ABP/uBO network form | Treating arbitrary plain strings as domains outside domains/hosts context. |
| Badfilter (maintenance) | `||example.com^$badfilter` (exactly mirroring target) | Safely disables a specific broken rule | Broad/mismatched badfilters that don't map clearly. |

### Formula selection rules (practical)

- Start with **hostname-anchored + separator**: `||host^`
- Add **minimum narrowing** needed: type (`$script`, `$image`, `$xhr`), party (`1p`/`3p`), domain scope.
- Prefer **specific exception** over broad exception.
- Prefer **plain static pattern** over regex.
- Prefer **domain-scoped cosmetic** over generic cosmetic.
- Prefer **simple selector** over procedural cosmetic.
- Prefer **specific param/modifier value** over wildcard/bare modifier.

## Practical optimization patterns

### 1) Normalize only where safe
Safe normalizations (typical):
- Trim trailing whitespace; normalize line endings to `\n`.
- Normalize network option spacing/order (only when option semantics are order-independent).
- Lowercase hostname/domain labels only (not paths, not query params, not regexes).
- Normalize case-insensitive option tokens only when safe (`script`, `3p`, `xhr`, `GET|POST` method token case).
- Convert hosts/domains entries to canonical ABP form: `||domain^`.
- Drop duplicate comments from merged body (keep one generated header).

Avoid by default:
- Rewriting regex filters.
- Rewriting paths/query strings/entities.
- Reordering options whose semantics may be positional/tool-specific.
- Merging/removing rules across different rule types (network vs cosmetic vs scriptlet).
- Removing exceptions (`@@`) unless you prove no behavior change.
- Collapsing broad+specific rules semantically (report-only unless proven).

### 2) Dedupe strategy
- **Primary (default):** exact dedupe on canonical key = `rule_type + normalized_text` (or equivalent stable key).
- Keep first occurrence (stable) and append source provenance.
- Do not dedupe across different types.
- Do not dedupe across/through `!#if` directive regions (treat directives as structural boundaries).
- Treat comments/metadata separately; generate a canonical header instead of copying all source headers.

### 3) Classify before indexing
Classify rules into deterministic buckets:
- `network_block`, `network_allow` (exception)
- `cosmetic_element`, `cosmetic_scriptlet`/style-injection/html/procedural (as applicable)
- `directive` (`!#...`)
- `comment/metadata` (usually excluded from merged body)
- `unknown/invalid` (kept in report; optionally retained as-is)

This enables stable ordering, useful stats, and safe handling.

### 4) Ordering/indexing for readability + stable diffs
Recommended section order:
1. Header (generated)
2. Network block
3. Network allow (exceptions)
4. Cosmetic element
5. Scriptlet/style injection / extended cosmetic
6. Unknown/invalid (review)
7. Directives preserved in original relative positions inside structural segments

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
- **AdGuard/uBO mixed lists:** preserve source syntax, but lint/report risky constructs (broad exceptions, regex-heavy rules, broad `removeparam`, unknown modifiers).

(For the tool itself: preserve these properties; do not “simplify” a specific rule into a broader one.)

## Firefox/uBO compatibility notes

- Target Firefox/uBO (MV2). Do not assume MV3/uBOL-only behavior.
- Keep `!#if` / `!#else` / `!#endif` directives intact and in-order; do not move them across unrelated sections.
- Do not emit unsupported/meaningless constructs (e.g., ABP `genericblock`; ABP `document` exception semantics differ). Flag instead of “fixing”.
- Hosts entries imply blocking behavior in uBO; conversion to `||domain^` is acceptable, but be mindful this can trigger strict blocking for navigations.
- Preserve `$important`, `$badfilter`, `$redirect*`, `$removeparam`, `$csp`, `$permissions`, `$all`, `$method`, `$to`, `$denyallow` and other supported options exactly unless you have a proven-safe canonicalization.

## Verification workflow (recommended for Wildfire)

1. **Build deterministically** from a pinned `sources.yaml`.
2. **Parse/load smoke test** against a pinned uBO engine build (no parser crashes; capture accepted/rejected counts).
3. **Differential test (critical for optimization):**
   - Baseline = original sources (or their combined evaluation)
   - Candidate = Wildfire output
   - Run same request corpus and DOM cosmetic fixtures
   - Fail on any decision diff (block/allow/redirect/modifier/cosmetic match where applicable)
4. **Real Firefox smoke test (nightly/release):** load produced list in real uBO, confirm list loads and known cases behave as expected.
5. **Report:** include source hashes/URLs, uBO engine version used for verification, rule counts by type, dedupe counts, conflicts/near-collisions, lint signals.

## When changing the Wildfire pipeline

- Add/adjust golden fixtures under `tests/fixtures/` for any syntax you touch.
- Prefer adding a conservative parser/classifier rule over guessing.
- If adding a new optimization, gate it behind config and default it OFF until differential tests pass.
- For syntax compatibility work (hosts/wildcards/ABP/AdGuard), add parse + roundtrip + differential cases.

## Quick checklist before emitting a list

- [ ] Header has title/version/homepage/expires/sources/count
- [ ] Output is deterministic (stable sort/format)
- [ ] No semantic-changing rewrites
- [ ] Dedupe is exact (or proven-safe) and provenance recorded
- [ ] Unknown/unsupported lines are reported (not silently mangled)
- [ ] `!#if` blocks preserved and boundaries respected
- [ ] Exceptions (`@@`) preserved and visible in their own section
- [ ] Report includes counts/conflicts/lint for review
