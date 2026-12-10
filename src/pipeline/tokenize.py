from __future__ import annotations

import re

from ..models import Rule, RuleType

# uBO-style token chars are effectively alphanumeric; we extract ASCII alnum runs.
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
# Separators that are common in URL filters; kept only for host extraction.
_HOST_RE = re.compile(r"^(?:@@)?\|\|([^\/^$*]+)")


def _pattern_for_tokens(text: str) -> str:
    t = text[2:] if text.startswith("@@") else text
    # regex network rule: /.../ or /.../$options
    if t.startswith("/") and (t.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", t))):
        # strip trailing options if regex+options
        if t.endswith("/"):
            return t[1:-1]
        # /regex/$opts
        return t[1:t.rfind("/$")]
    return t.split("$", 1)[0]


def extract_tokens(text: str) -> list[str]:
    """Extract deterministic tokens from a network filter pattern.

    Tokens are lowercase alphanumeric runs. This is a practical tokenizer for
    indexing/perf analysis; it does not alter rule semantics.
    """
    pattern = _pattern_for_tokens(text)
    if not pattern:
        return []
    toks = [m.group(0).lower() for m in _TOKEN_RE.finditer(pattern)]
    # de-dup while preserving first occurrence
    seen: set[str] = set()
    out: list[str] = []
    for tok in toks:
        if len(tok) < 2 or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out


def primary_token(tokens: list[str]) -> str | None:
    if not tokens:
        return None
    # Prefer longest token; tie-break on earliest occurrence (already preserved) then lexical for stability.
    best = tokens[0]
    for tok in tokens[1:]:
        if len(tok) > len(best) or (len(tok) == len(best) and tok < best):
            # but keep earliest-position bias only when clearly better? deterministic either way
            # choose lexical on tie to avoid position-only instability across equivalent forms
            if len(tok) > len(best):
                best = tok
            elif len(tok) == len(best) and tok < best:
                best = tok
    return best


def host_hint(text: str) -> str:
    m = _HOST_RE.match(text)
    if not m:
        return ""
    return m.group(1).lower()


def tokenize_rule(rule: Rule) -> Rule:
    """Attach token metadata for network rules (for onBeforeRequest-style fast lookup analysis)."""
    if rule.type not in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}:
        return rule
    toks = extract_tokens(rule.text)
    rule.meta["tokens"] = toks
    rule.meta["token_count"] = len(toks)
    pt = primary_token(toks)
    if pt:
        rule.meta["primary_token"] = pt
    host = host_hint(rule.text)
    if host:
        rule.meta["host_hint"] = host
    rule.meta["tokenizable"] = bool(toks)
    return rule
