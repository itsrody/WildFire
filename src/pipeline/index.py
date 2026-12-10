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


def _network_sort_key(rule: Rule) -> tuple[str, str, str]:
    text = rule.text
    # Prefer token metadata (uBO-like dispatch token) for locality/indexing.
    primary = (rule.meta.get("primary_token") or "").lower()
    token = text
    if token.startswith("@@"):
        token = token[2:]
    if token.startswith("||"):
        token = token[2:]
    elif token.startswith("|"):
        token = token.lstrip("|")
    for prefix in ("https://", "http://"):
        if token.startswith(prefix):
            token = token[len(prefix):]
    host = token.split("^", 1)[0].split("/", 1)[0].split("$", 1)[0].lower()
    # Group tokenizable rules by dispatch token, then host, then full text.
    # Untokenizable/generic rules (no primary token) sort last under '~'.
    bucket = primary if primary else ("~" if not host or host == "*" else host)
    return (bucket, host, rule.text.lower())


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
        token_buckets: dict[str, int] = defaultdict(int)
        for r in bucket:
            host = _network_sort_key(r)[1] if rtype in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW} else _cosmetic_sort_key(r)[0]
            host = host or "*"
            # keep index compact: bucket by first label/domain
            domains[host] += 1
            if rtype in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}:
                token_buckets[(r.meta.get('primary_token') or '~').lower()] += 1
        index[rtype.value] = {
            "title": SECTION_TITLES.get(rtype, rtype.value),
            "count": len(bucket),
            "domains": len(domains),
        }
        if token_buckets:
            index[rtype.value]["token_buckets"] = len(token_buckets)
            index[rtype.value]["token_bucket_histogram"] = {
                "1": sum(1 for v in token_buckets.values() if v == 1),
                "2_10": sum(1 for v in token_buckets.values() if 2 <= v <= 10),
                "11_100": sum(1 for v in token_buckets.values() if 11 <= v <= 100),
                "101_1000": sum(1 for v in token_buckets.values() if 101 <= v <= 1000),
                "1001_plus": sum(1 for v in token_buckets.values() if v >= 1001),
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
