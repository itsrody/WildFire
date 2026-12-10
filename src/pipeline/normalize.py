from __future__ import annotations

import re

from ..models import Rule, RuleType

_WS_RE = re.compile(r"[ \t]+")
# conservative host matcher: hostname labels + optional port, no wildcards/path chars except leading/trailing anchors handled outside
_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::[0-9]+)?$")


def _lowercase_host(host: str) -> str:
    # Hostnames are case-insensitive; lowercasing is safe and improves dedupe.
    # Only apply to obvious hostname[:port] tokens.
    if not host or not _HOST_RE.match(host):
        return host
    return host.lower()


def _normalize_options(option_str: str) -> str:
    # Preserve semantics: only trim whitespace around commas and sort options for stability.
    # For known host-list options, lowercase hostnames/domains only (not paths).
    parts = [p.strip() for p in option_str.split(",") if p.strip()]
    if not parts:
        return ""

    normalized: list[str] = []
    for p in parts:
        if "=" in p:
            name, value = p.split("=", 1)
            lname = name.strip().lower()
            if lname in {"domain", "from", "to", "denyallow"} and value:
                # domain-like lists: keep separators/negation/markers, lowercase host labels only
                items = []
                for item in value.split("|"):
                    s = item.strip()
                    if not s:
                        continue
                    prefix = ""
                    while s and s[0] in "~":
                        prefix += s[0]
                        s = s[1:]
                    # entity suffix like example.* should keep wildcard marker but lowercase label
                    if s.endswith(".*"):
                        core = s[:-2]
                        items.append(prefix + _lowercase_host(core) + ".*")
                    else:
                        items.append(prefix + _lowercase_host(s))
                if items:
                    normalized.append(f"{lname}={ '|'.join(items) }")
                    continue
            # default: lowercase option name (case-insensitive), preserve value case (can be regex/path/opaque)
            lname = name.strip().lower()
            if lname == "method" and value:
                # HTTP methods are case-insensitive tokens
                methods = [m.strip().upper() for m in value.split("|") if m.strip()]
                normalized.append(f"{lname}={'|'.join(methods)}")
            else:
                normalized.append(f"{lname}={value.strip()}")
        else:
            # boolean/simple option token; case-insensitive
            normalized.append(p.lower() if re.fullmatch(r"[~a-zA-Z0-9_-]+", p) else p)

    # stable sort by lowercase for deterministic output; option semantics are generally order-independent
    normalized.sort(key=lambda s: s.lower())
    return ",".join(normalized)


def _normalize_network(text: str) -> str:
    # split off options, being careful not to split regex rules like /...$.../
    # ABP options come after '$' in network rules. Regex rules are /.../.
    if text.startswith("/") and text.endswith("/"):
        return text

    has_options = False
    options = ""
    pattern = text
    if "$" in text:
        left, sep, right = text.rpartition("$")
        # if right looks like options (contains =,comma, or known tokens) treat as options
        if right and re.fullmatch(r"[~a-zA-Z0-9_.,|=*~!:-]+", right):
            options = _normalize_options(right)
            pattern = left.strip()
            has_options = True
        else:
            pattern = text

    # Safe canonicalization: lowercase hostname in host-anchored patterns only.
    # Examples: ||EXAMPLE.COM^, ||Example.com/path, @@||Example.com^$script
    m = re.match(r"^(@@)?(\|\|)([^/\^$]+)(.*)$", pattern)
    if m:
        prefix = (m.group(1) or "") + m.group(2)
        host = _lowercase_host(m.group(3))
        rest = m.group(4)
        pattern = prefix + host + rest

    if has_options:
        return f"{pattern}${options}" if options else pattern
    return pattern


_COSMETIC_MARKERS = [
    "#@$?#", "#$?#", "#@%#", "#%#", "#@?#", "#@#$#", "#@##", "#@#",
    "##+js(", "#@#+js(", "#$#", "#?#", "##",
]


def _split_cosmetic(text: str) -> tuple[str, str, str] | None:
    # returns (domains, marker, selector/body)
    best = None
    for m in _COSMETIC_MARKERS:
        idx = text.find(m)
        if idx == -1:
            continue
        if idx > 0 and text[idx - 1] == ":":
            continue
        if best is None or idx < best[0] or (idx == best[0] and len(m) > len(best[1])):
            best = (idx, m)
    if not best:
        return None
    idx, marker = best
    return text[:idx], marker, text[idx + len(marker):]


def _normalize_cosmetic_domains(domains: str) -> str:
    if not domains:
        return ""
    # Trim spaces around commas; preserve domain tokens/case to avoid semantic surprises.
    parts = [p.strip() for p in domains.split(",")]
    out = [p for p in parts if p]
    return ",".join(out)


def _replace_outside_quotes(s: str, pattern: re.Pattern[str], repl: str) -> str:
    out: list[str] = []
    i = 0
    quote: str | None = None
    esc = False
    while i < len(s):
        ch = s[i]
        if esc:
            out.append(ch); esc = False; i += 1; continue
        if ch == "\\":
            out.append(ch); esc = True; i += 1; continue
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            out.append(ch); quote = ch; i += 1; continue
        m = pattern.match(s, i)
        if m:
            out.append(m.expand(repl))
            i = m.end() if m.end() > i else i + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)



def _normalize_procedural_selector(selector: str) -> str:
    """Conservative formatting for procedural/extended cosmetic selectors.

    Preserves selector meaning: trims outer whitespace and normalizes only
    operator-name -> '(' spacing outside quotes. Does NOT collapse/alter spaces
    inside args (has-text/matches-css/xpath text can be whitespace-sensitive).
    """
    s = selector.strip()
    if not s:
        return s
    # Only safe normalization outside quotes.
    s = _replace_outside_quotes(
        s,
        re.compile(r":(has-text|has|matches-css(?:-before|-after)?|upward|xpath|nth-ancestor|watch-attr|remove-attr|remove-class|remove|style|min-text-length|matches-prop|matches-attr|matches-media|-abp-contains|-abp-has)\s+\("),
        r":\1(",
    )
    return s





def _normalize_cosmetic(text: str) -> str:
    parts = _split_cosmetic(text.strip())
    if not parts:
        return text.strip()
    domains, marker, body = parts
    domains_norm = _normalize_cosmetic_domains(domains)

    # Scriptlets/AdGuard JS injections: preserve body except outer trim.
    if "+js(" in marker or marker in ("#%#", "#@%#"):
        return f"{domains_norm}{marker}{body.strip()}"

    # Style-injection cosmetics: preserve body except outer trim.
    if marker in ("#$#", "#@$#", "#$?#", "#@$?#"):
        return f"{domains_norm}{marker}{body.strip()}"

    # Procedural/extended cosmetic selectors (#?#/#@?# and uBO procedural pseudo-ops)
    is_procedural = marker in ("#?#", "#@?#") or any(op in body for op in (
        ":has-text(", ":has(", ":upward(", ":matches-css", ":xpath(", ":remove(", ":remove-attr(",
        ":remove-class(", ":style(", ":nth-ancestor(", ":watch-attr(", ":min-text-length(", ":matches-prop(",
        ":matches-attr(", ":matches-media(", ":-abp-contains(", ":-abp-has(",
    ))
    if is_procedural:
        body_norm = _normalize_procedural_selector(body)
        return f"{domains_norm}{marker}{body_norm}"

    # Plain element-hiding cosmetics: preserve selector except outer trim.
    return f"{domains_norm}{marker}{body.strip()}"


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
