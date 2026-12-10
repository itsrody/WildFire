from __future__ import annotations

from ..models import Rule, RuleType


def dedupe_rules(rules: list[Rule]) -> tuple[list[Rule], dict]:
    """Exact dedupe by canonical key. Preserves first-seen order.

    Comments/metadata/empty lines are not globally deduped except exact-empty collapse
    (we drop empties). Metadata from sources is dropped from the merged body; the emitter
    generates its own header.
    """
    seen: dict[str, Rule] = {}
    out: list[Rule] = []
    duplicates = 0
    kept = 0

    for rule in rules:
        if rule.type in {RuleType.EMPTY, RuleType.COMMENT, RuleType.METADATA}:
            # skip: emitter will create canonical header; keep stats via caller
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
    }
    return out, stats
