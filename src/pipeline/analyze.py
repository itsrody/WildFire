from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..models import Rule, RuleType
from .rewrite import detect_adguard_leftovers, detect_rewrite_candidates
from .tokenize import extract_tokens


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


def _has_option(text: str, name: str) -> bool:
    if "$" not in text:
        return False
    opts = text.rsplit("$", 1)[-1].lower()
    return re.search(rf"(^|,|~){re.escape(name.lower())}(=|,|$)", opts) is not None


def analyze(rules: list[Rule], *, source_ids: list[str] | None = None) -> dict:
    type_counts: Counter[str] = Counter()
    category_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    invalid: list[dict] = []
    conflicts: list[dict] = []
    near_collisions: list[dict] = []
    redundant_exception_candidates: list[dict] = []
    lint: dict[str, int] = {
        "regex_network_rules": 0,
        "broad_exception_rules": 0,
        "exception_rules": 0,
        "important_rules": 0,
        "removeparam_rules": 0,
        "redirect_rules": 0,
        "csp_rules": 0,
        "replace_rules": 0,
        "generic_cosmetic_rules": 0,
        "scriptlet_rules": 0,
        "adguard_scriptlet_unrewritten": 0,
        "adguard_js_injection_rules": 0,
        "adguard_html_filtering_rules": 0,
        "adguard_specific_option_rules": 0,
        "hosts_line_leftovers": 0,
        "wildcard_redundant_sequences": 0,
        "abp_legacy_option_aliases": 0,
        "untokenizable_network_rules": 0,
    }
    lint_examples: dict[str, list[str]] = {k: [] for k in lint.keys()}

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

        # Performance/quality lint signals (report-only; no auto-removal)
        text = r.text
        ag = detect_adguard_leftovers(text)
        for k, lint_key in [
            ("adguard_scriptlet_unrewritten", "adguard_scriptlet_unrewritten"),
            ("adguard_js_injection", "adguard_js_injection_rules"),
            ("adguard_html_filtering", "adguard_html_filtering_rules"),
            ("adguard_specific_option", "adguard_specific_option_rules"),
        ]:
            if ag.get(k):
                lint[lint_key] += 1
                if len(lint_examples[lint_key]) < 20:
                    lint_examples[lint_key].append(text)
        rc = detect_rewrite_candidates(text)
        for k, lint_key in [
            ("hosts_line_candidate", "hosts_line_leftovers"),
            ("wildcard_redundant_sequence", "wildcard_redundant_sequences"),
            ("abp_legacy_option_alias", "abp_legacy_option_aliases"),
        ]:
            if rc.get(k):
                lint[lint_key] += 1
                if len(lint_examples[lint_key]) < 20:
                    lint_examples[lint_key].append(text)
        if r.type in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}:
            is_regex = text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text)))
            if is_regex:
                lint["regex_network_rules"] += 1
                if len(lint_examples["regex_network_rules"]) < 20: lint_examples["regex_network_rules"].append(text)
            # Tokenization helps onBeforeRequest-style dispatch/indexing in uBO.
            # Flag network rules that yield no usable token (rare but perf-relevant).
            toks = extract_tokens(text)
            if not toks and not is_regex:
                lint["untokenizable_network_rules"] += 1
                if len(lint_examples["untokenizable_network_rules"]) < 20:
                    lint_examples["untokenizable_network_rules"].append(text)
            if _has_option(text, "important"):
                lint["important_rules"] += 1
                if len(lint_examples["important_rules"]) < 20: lint_examples["important_rules"].append(text)
            if _has_option(text, "removeparam"):
                lint["removeparam_rules"] += 1
                if len(lint_examples["removeparam_rules"]) < 20: lint_examples["removeparam_rules"].append(text)
            if _has_option(text, "redirect") or _has_option(text, "redirect-rule"):
                lint["redirect_rules"] += 1
                if len(lint_examples["redirect_rules"]) < 20: lint_examples["redirect_rules"].append(text)
            if _has_option(text, "csp"):
                lint["csp_rules"] += 1
                if len(lint_examples["csp_rules"]) < 20: lint_examples["csp_rules"].append(text)
            if _has_option(text, "replace"):
                lint["replace_rules"] += 1
                if len(lint_examples["replace_rules"]) < 20: lint_examples["replace_rules"].append(text)

            nk = _network_key(r)
            by_network_key[nk].add(r.type)
            if len(by_network_examples[nk]) < 4:
                by_network_examples[nk].append(text)

            base = _base_pattern(text)
            kind = "allow" if r.type == RuleType.NETWORK_ALLOW else "block"
            by_base[base][kind].add(text)
            if len(by_base_examples[base]) < 6:
                by_base_examples[base].append(text)

            if r.type == RuleType.NETWORK_ALLOW:
                lint["exception_rules"] += 1
                # Broad exception heuristic: @@||domain^ or @@||domain.tld/ with no narrowing options beyond very generic ones
                base_no_opts = text[2:].split("$", 1)[0]
                opts = text.split("$", 1)[1] if "$" in text else ""
                narrow_tokens = ("domain=", "from=", "to=", "denyallow=", "script", "image", "xhr", "xmlhttprequest", "subdocument", "stylesheet", "font", "media", "object", "ping", "websocket", "method=")
                has_narrow = any(tok in opts for tok in narrow_tokens)
                looks_broad = base_no_opts.startswith("||") and (base_no_opts.endswith("^") or base_no_opts.endswith("^/"))
                if looks_broad and not has_narrow:
                    lint["broad_exception_rules"] += 1
                    if len(lint_examples["broad_exception_rules"]) < 20: lint_examples["broad_exception_rules"].append(text)

        elif r.type == RuleType.COSMETIC_ELEMENT:
            # generic cosmetic (no domain before ## / #@# / #?# etc.) is often costly
            if text.startswith(("#@#", "##", "#?#", "#@?#", "#$#", "#@$#")):
                lint["generic_cosmetic_rules"] += 1
                if len(lint_examples["generic_cosmetic_rules"]) < 20: lint_examples["generic_cosmetic_rules"].append(text)
        elif r.type == RuleType.COSMETIC_SCRIPTLET:
            lint["scriptlet_rules"] += 1
            if len(lint_examples["scriptlet_rules"]) < 20: lint_examples["scriptlet_rules"].append(text)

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
        "lint": lint,
        "lint_examples": lint_examples,
    }
