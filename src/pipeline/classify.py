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
_SCRIPTLET_RE = re.compile(r"##\+js\(|#@#\+js\(|#\$\?#|#@#\+js\(")


def _has_cosmetic_marker(text: str) -> str | None:
    # find earliest cosmetic marker occurrence; ignore URL fragments by heuristic:
    # ABP cosmetic markers appear as '#@#', '##', '#?#', '#$#' (and combos) where the
    # char before '#' is not ':' (to avoid http://...#frag) - but uBO rules are lines not URLs.
    # We still guard: a lone '#' is not cosmetic unless followed by marker chars.
    markers = ["#@?##", "#@?#", "#@##", "#@#$?#", "#@#$#", "#$?#", "#$#",
               "#@#?##", "#@#?#", "#?#", "##+js(", "#@#+js(", "##", "#@#"]
    # simpler: scan for known tokens
    for m in ["#@$?#", "#$?#", "#@?#", "#@#$#", "#@##", "#@#",
              "##+js(", "#@#+js(", "#$#", "#?#", "##"]:
        idx = text.find(m)
        if idx == -1:
            continue
        # guard against protocol fragments like "http://foo.com#anchor" -> unlikely in filter lists
        # but cosmetic rules usually look like domain##selector; allow if idx>0
        if idx == 0:
            # ##selector (domain-less cosmetic) is valid
            return m
        # if preceded by ':' it may be a URL fragment; require marker pattern
        if text[idx - 1] == ":":
            continue
        return m
    return None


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
        # scriptlet detection
        after = text.split(marker, 1)[1] if marker in text else ""
        if "+js(" in marker or "+js(" in text[text.find(marker):text.find(marker) + len(marker) + 4]:
            rule.type = RuleType.COSMETIC_SCRIPTLET
        elif after.lstrip().startswith("+js("):
            rule.type = RuleType.COSMETIC_SCRIPTLET
        elif "#$#" in marker or "#$?#" in marker:
            # style/scriptlet-ish injection; treat as scriptlet/style cosmetic bucket
            rule.type = RuleType.COSMETIC_SCRIPTLET
        else:
            rule.type = RuleType.COSMETIC_ELEMENT
        rule.meta["cosmetic_marker"] = marker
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
        return rule

    # last resort
    rule.type = RuleType.UNKNOWN
    return rule
