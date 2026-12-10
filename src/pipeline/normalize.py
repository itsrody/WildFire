from __future__ import annotations

import re

from ..models import Rule, RuleType

_WS_RE = re.compile(r"[ \t]+")


def _normalize_options(option_str: str) -> str:
    # Preserve semantics: only trim whitespace around commas and sort options for stability.
    # Do NOT reorder options that are order-sensitive in exotic cases except we keep
    # domain= / denyallow= / rewrite= payloads intact; simple split is safe for most.
    parts = [p.strip() for p in option_str.split(",") if p.strip()]
    if not parts:
        return ""
    # stable sort by lowercase for deterministic output; option semantics are generally order-independent
    parts.sort(key=lambda s: s.lower())
    return ",".join(parts)


def _normalize_network(text: str) -> str:
    # split off options, being careful not to split regex rules like /...$.../
    # ABP options come after '$' in network rules. Regex rules are /.../.
    if text.startswith("/") and text.endswith("/"):
        return text

    # find option separator: first '$' that is not obviously part of regex body is tricky.
    # Heuristic: use last '$' when the rule contains option-like tokens, else first.
    # Also ignore '$' inside cosmetic rules (already classified out).
    if "$" not in text:
        return text

    # Common case: single $
    left, sep, right = text.rpartition("$")
    # if right looks like options (contains =,comma, or known tokens) treat as options
    if right and re.fullmatch(r"[~a-zA-Z0-9_.,|=*~!:-]+", right):
        opts = _normalize_options(right)
        left = left.strip()
        return f"{left}${opts}" if opts else left
    # fallback: no normalization
    return text


def _normalize_cosmetic(text: str) -> str:
    # keep selector/scriptlet payload intact; only trim outer whitespace
    return text.strip()


def normalize_rule(rule: Rule) -> Rule:
    text = rule.text.strip()
    if rule.type in {RuleType.COMMENT, RuleType.METADATA, RuleType.DIRECTIVE}:
        # normalize trailing spaces but keep content/semantics
        rule.text = text.rstrip()
        # directives must not be deduped/merged by key logic; keep unique key
        if rule.type == RuleType.DIRECTIVE:
            rule.key = f"directive:{id(rule)}:{rule.text}"
        else:
            rule.key = f"{rule.type.value}:{rule.text.lower()}"
        return rule
    if rule.type == RuleType.EMPTY:
        rule.text = ""
        rule.key = "empty:"
        return rule

    if rule.type in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW, RuleType.UNKNOWN}:
        # collapse accidental double spaces (rare) but don't touch pattern chars otherwise
        text = _WS_RE.sub(" ", text).strip()
        # remove spaces around $ and commas in options
        text = re.sub(r"\s*\$\s*", "$", text)
        text = _normalize_network(text)
        rule.text = text
    elif rule.type in {RuleType.COSMETIC_ELEMENT, RuleType.COSMETIC_SCRIPTLET}:
        rule.text = _normalize_cosmetic(text)
    else:
        rule.text = text

    # canonical dedupe key: type + normalized text
    rule.key = f"{rule.type.value}:{rule.text}"
    return rule
