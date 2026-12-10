from __future__ import annotations

from collections import defaultdict

from ..models import Rule, RuleType

# deterministic section order
SECTION_ORDER = [
    RuleType.NETWORK_BLOCK,
    RuleType.NETWORK_ALLOW,
    RuleType.COSMETIC_ELEMENT,
    RuleType.COSMETIC_SCRIPTLET,
    RuleType.UNKNOWN,
    RuleType.INVALID,
]

SECTION_TITLES = {
    RuleType.NETWORK_BLOCK: "Network filters (block)",
    RuleType.NETWORK_ALLOW: "Network filters (allow / exceptions)",
    RuleType.COSMETIC_ELEMENT: "Cosmetic filters (element hiding)",
    RuleType.COSMETIC_SCRIPTLET: "Cosmetic filters (scriptlets / style injection)",
    RuleType.UNKNOWN: "Unclassified (review)",
    RuleType.INVALID: "Invalid (review)",
}


def _network_sort_key(rule: Rule) -> tuple[str, str]:
    text = rule.text
    # sort by domain-ish token then full text for stability
    token = text
    if token.startswith("@@"):
        token = token[2:]
    if token.startswith("||"):
        token = token[2:]
    elif token.startswith("|"):
        token = token.lstrip("|")
    # strip leading protocol markers
    for prefix in ("https://", "http://"):
        if token.startswith(prefix):
            token = token[len(prefix):]
    # key on host-ish portion
    host = token.split("^", 1)[0].split("/", 1)[0].split("$", 1)[0].lower()
    return (host, rule.text.lower())


def _cosmetic_sort_key(rule: Rule) -> tuple[str, str]:
    text = rule.text
    # split domain list from selector
    for marker in ["#@$?#", "#$?#", "#@?#", "#@#$#", "#@##", "#@#",
                   "##+js(", "#@#+js(", "#$#", "#?#", "##"]:
        if marker in text:
            domain, selector = text.split(marker, 1)
            return (domain.lower(), (marker + selector).lower())
    return ("", text.lower())


def index_rules(rules: list[Rule]) -> tuple[list[Rule], dict]:
    """Return deterministically sorted rules and an index summary."""
    buckets: dict[RuleType, list[Rule]] = defaultdict(list)
    for r in rules:
        buckets[r.type].append(r)

    ordered: list[Rule] = []
    index: dict[str, dict] = {}

    for rtype in SECTION_ORDER:
        bucket = buckets.get(rtype, [])
        if not bucket:
            continue
        if rtype in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}:
            bucket.sort(key=_network_sort_key)
        else:
            bucket.sort(key=_cosmetic_sort_key)

        # record index info
        domains: dict[str, int] = defaultdict(int)
        for r in bucket:
            host = _network_sort_key(r)[0] if rtype in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW} else _cosmetic_sort_key(r)[0]
            host = host or "*"
            # keep index compact: bucket by first label/domain
            domains[host] += 1
        index[rtype.value] = {
            "title": SECTION_TITLES.get(rtype, rtype.value),
            "count": len(bucket),
            "domains": len(domains),
        }
        ordered.extend(bucket)

    # any types not in SECTION_ORDER (shouldn't happen)
    for rtype, bucket in buckets.items():
        if rtype in SECTION_ORDER:
            continue
        bucket.sort(key=lambda r: r.text.lower())
        index[rtype.value] = {"title": rtype.value, "count": len(bucket)}
        ordered.extend(bucket)

    return ordered, index
