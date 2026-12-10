from __future__ import annotations

from collections import Counter, defaultdict

from ..models import Rule, RuleType


def _network_key(rule: Rule) -> str:
    """Key for conflict detection: same pattern but differing allow/block."""
    text = rule.text
    if text.startswith("@@"):
        text = text[2:]
    return text


def analyze(rules: list[Rule], *, source_ids: list[str] | None = None) -> dict:
    type_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    invalid: list[dict] = []
    conflicts: list[dict] = []

    # conflict detection: same network pattern seen as both block and allow
    by_network_key: dict[str, set[RuleType]] = defaultdict(set)
    by_network_examples: dict[str, list[str]] = defaultdict(list)

    for r in rules:
        type_counts[r.type.value] += 1
        category_counts[r.category] += 1
        source_counts[r.source_id] += 1
        if r.type == RuleType.INVALID:
            invalid.append({"source": r.source_id, "text": r.text, "raw": r.raw})
        if r.type in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}:
            nk = _network_key(r)
            by_network_key[nk].add(r.type)
            if len(by_network_examples[nk]) < 4:
                by_network_examples[nk].append(r.text)

    for nk, types in by_network_key.items():
        if RuleType.NETWORK_BLOCK in types and RuleType.NETWORK_ALLOW in types:
            conflicts.append(
                {
                    "pattern": nk,
                    "examples": by_network_examples[nk],
                    "note": "same pattern appears as both block and allow (may be intentional)",
                }
            )

    # ensure all configured sources appear in report
    if source_ids:
        for sid in source_ids:
            source_counts.setdefault(sid, 0)

    return {
        "total_rules": len(rules),
        "by_type": dict(type_counts.most_common()),
        "by_category": dict(category_counts.most_common()),
        "by_source": dict(sorted(source_counts.items())),
        "invalid_count": len(invalid),
        "invalid": invalid[:200],
        "conflict_count": len(conflicts),
        "conflicts": conflicts[:200],
    }
