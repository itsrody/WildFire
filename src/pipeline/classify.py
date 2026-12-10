from __future__ import annotations

import re

from ..models import Rule, RuleType

# cosmetic markers: order matters (longer/more specific first)
_COSMETIC_MARKERS = [
    "#$?#", "#$#",
    "#@?#", "#@#",
    "#?#", "##",
    "#@?#", "#@##",
]

# network exception markers
_EXCEPTION_PREFIX = "@@"
# scriptlet marker detection (uBO and AdGuard source forms)
_SCRIPTLET_MARKERS = ("##+js(", "#@#+js(", "#%#//scriptlet(", "#@%#//scriptlet(")

# AdGuard HTML filtering markers (not native uBO network/cosmetic syntax)
_AG_HTML_MARKERS = ("$$", "$@$")

# Cosmetic markers: check longer/more specific first.
_COSMETIC_MARKERS = [
    "#@$?#", "#$?#", "#@%#", "#%#", "#@?#", "#@#$#", "#@##", "#@#",
    "##+js(", "#@#+js(", "#$#", "#?#", "##",
]


def _has_cosmetic_marker(text: str) -> str | None:
    # Find earliest cosmetic marker occurrence; ignore URL fragments by heuristic:
    # cosmetic markers usually follow a domain list, not ':' from URL scheme.
    best: tuple[int, str] | None = None
    for m in _COSMETIC_MARKERS:
        idx = text.find(m)
        if idx == -1:
            continue
        if idx > 0 and text[idx - 1] == ":":
            # likely URL fragment (http://example.com#anchor)
            continue
        if best is None or idx < best[0] or (idx == best[0] and len(m) > len(best[1])):
            best = (idx, m)
    return best[1] if best else None


def classify_rule(rule: Rule) -> Rule:
    if rule.type in {RuleType.COMMENT, RuleType.METADATA, RuleType.EMPTY, RuleType.DIRECTIVE}:
        return rule

    text = rule.text.strip()
    if not text:
        rule.type = RuleType.EMPTY
        rule.text = ""
        return rule

    marker = _has_cosmetic_marker(text)
    if marker is not None:
        # scriptlet/style/HTML-like injection detection
        after = text.split(marker, 1)[1] if marker in text else ""
        if marker in ("#%#", "#@%#"):
            if after.lstrip().startswith("//scriptlet("):
                rule.type = RuleType.COSMETIC_SCRIPTLET
                rule.meta["adguard_scriptlet"] = True
            else:
                # AdGuard JS injection rule (non-scriptlet). Not uBO native syntax.
                rule.type = RuleType.UNKNOWN
                rule.meta["adguard_js_injection"] = True
            rule.meta["cosmetic_marker"] = marker
            return rule
        if "+js(" in marker or after.lstrip().startswith("+js("):
            rule.type = RuleType.COSMETIC_SCRIPTLET
        elif "#$#" in marker or "#$?#" in marker:
            # style/scriptlet-ish injection; treat as scriptlet/style cosmetic bucket
            rule.type = RuleType.COSMETIC_SCRIPTLET
        else:
            rule.type = RuleType.COSMETIC_ELEMENT
        rule.meta["cosmetic_marker"] = marker
        return rule

    # AdGuard HTML filtering ($$ / $@$) is not native uBO syntax; classify as unknown for reporting/rewrite decisions.
    if any(m in text for m in _AG_HTML_MARKERS):
        rule.type = RuleType.UNKNOWN
        rule.meta["adguard_html_filtering"] = True
        return rule

    if text.startswith(_EXCEPTION_PREFIX):
        rule.type = RuleType.NETWORK_ALLOW
        return rule

    # heuristic: network rules usually contain ||, |, ^, /, or are domain-like with options
    # If it looks like a plain domain, treat as network block candidate but mark unknown-ish
    if text.startswith("/") and text.endswith("/"):
        # regex network rule
        rule.type = RuleType.NETWORK_BLOCK
        rule.meta["regex"] = True
        return rule

    if any(tok in text for tok in ("||", "^", "$", "|http", "|https", "://")) or text.startswith("|"):
        rule.type = RuleType.NETWORK_BLOCK
        if "*" in text:
            rule.meta["wildcard"] = True
        return rule

    # common ABP path/pattern forms (seen in uBO lists): /path..., /path$opts, /path|
    if text.startswith("/") and not text.startswith("//"):
        rule.type = RuleType.NETWORK_ALLOW if text.startswith("@@") else RuleType.NETWORK_BLOCK
        # @@ was already handled, but keep safe
        if text.startswith("@@/"):
            rule.type = RuleType.NETWORK_ALLOW
        return rule

    # fallback: common URL/path/query patterns used by ABP/uBO lists
    if " " not in text and not text.startswith("!") and any(c in text for c in (".", "/", "^", "*", "?", "=", "&", "|")):
        rule.type = RuleType.NETWORK_BLOCK
        rule.meta["pattern_fallback"] = True
        if "*" in text:
            rule.meta["wildcard"] = True
        return rule

    # last resort
    rule.type = RuleType.UNKNOWN
    return rule
