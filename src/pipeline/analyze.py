from __future__ import annotations

from collections import Counter, defaultdict

from ..models import Rule, RuleType


def _network_key(rule: Rule) -> str:
    """Key for conflict detection: same pattern but differing allow/block."""
    text = rule.text
    if text.startswith("@@"):
        text = text[2:]
    return text


def _base_pattern(text: str) -> str:
    """Base network pattern without options, for report-only near-collision checks."""
    t = text[2:] if text.startswith("@@") else text
    # regex rule /.../ may contain $; leave as-is
    if t.startswith("/") and t.endswith("/"):
        return t
    return t.split("$", 1)[0]


def analyze(rules: list[Rule], *, source_ids: list[str] | None = None) -> dict:
    type_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    invalid: list[dict] = []
    conflicts: list[dict] = []
    near_collisions: list[dict] = []
    redundant_exception_candidates: list[dict] = []

    # conflict detection: same network pattern seen as both block and allow
    by_network_key: dict[str, set[RuleType]] = defaultdict(set)
    by_network_examples: dict[str, list[str]] = defaultdict(list)
    # near-collision: same base pattern, different full rules/options
    by_base: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"block": set(), "allow": set()})
    by_base_examples: dict[str, list[str]] = defaultdict(list)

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

            base = _base_pattern(r.text)
            kind = "allow" if r.type == RuleType.NETWORK_ALLOW else "block"
            by_base[base][kind].add(r.text)
            if len(by_base_examples[base]) < 6:
                by_base_examples[base].append(r.text)

    for nk, types in by_network_key.items():
        if RuleType.NETWORK_BLOCK in types and RuleType.NETWORK_ALLOW in types:
            conflicts.append(
                {
                    "pattern": nk,
                    "examples": by_network_examples[nk],
                    "note": "same pattern appears as both block and allow (may be intentional)",
                }
            )

    for base, kinds in by_base.items():
        block_rules = kinds["block"]
        allow_rules = kinds["allow"]
        # near-collision: same base pattern but multiple distinct full variants (options differ)
        total_variants = len(block_rules | allow_rules)
        if total_variants > 1:
            near_collisions.append({
                "base_pattern": base,
                "variant_count": total_variants,
                "block_variants": len(block_rules),
                "allow_variants": len(allow_rules),
                "examples": by_base_examples[base],
            })
        # report-only redundant exception candidate: allow exists but no block for same base
        if allow_rules and not block_rules:
            # keep small sample; this is heuristic only
            if len(redundant_exception_candidates) < 200:
                redundant_exception_candidates.append({
                    "base_pattern": base,
                    "examples": list(sorted(allow_rules))[:4],
                    "note": "exception has no matching block base pattern in merged set (heuristic, report-only)",
                })

    # keep reports bounded
    near_collisions.sort(key=lambda x: (-x["variant_count"], x["base_pattern"]))
    near_collisions = near_collisions[:200]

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
        "near_collision_count": len(near_collisions),
        "near_collisions": near_collisions,
        "redundant_exception_candidate_count": len(redundant_exception_candidates),
        "redundant_exception_candidates": redundant_exception_candidates[:200],
    }
