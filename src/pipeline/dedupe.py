from __future__ import annotations

from ..models import Rule, RuleType


def dedupe_rules(rules: list[Rule], seen: dict[str, Rule] | None = None) -> tuple[list[Rule], dict]:
    """Exact dedupe by canonical key.

    - Drops comments/metadata/empties from merged body (emitter generates header).
    - Preserves pre-parsing directives (`!#...`) in place and never dedupes them.
    - Dedupes rules by key; pass a shared `seen` dict across segments to dedupe globally
      without reordering across structural directive boundaries.
    """
    if seen is None:
        seen = {}
    out: list[Rule] = []
    duplicates = 0
    kept = 0
    directives_kept = 0

    for rule in rules:
        if rule.type in {RuleType.EMPTY, RuleType.COMMENT, RuleType.METADATA}:
            continue
        if rule.type == RuleType.DIRECTIVE:
            rule.origin_sources = [rule.source_id]
            out.append(rule)
            directives_kept += 1
            continue
        key = rule.key or f"{rule.type.value}:{rule.text}"
        if key in seen:
            existing = seen[key]
            if rule.source_id not in existing.origin_sources:
                existing.origin_sources.append(rule.source_id)
            duplicates += 1
            continue
        rule.origin_sources = [rule.source_id]
        seen[key] = rule
        out.append(rule)
        kept += 1

    stats = {
        "input_rules": len(rules),
        "deduped_duplicates": duplicates,
        "unique_rules": kept,
        "directives_kept": directives_kept,
    }
    return out, stats
