from __future__ import annotations

import re

from ..models import Rule, RuleType

_HOSTS_LINE_RE = re.compile(r"^(?P<ip>0\.0\.0\.0|127\.0\.0\.1|::1?|::0)\s+(?P<host>[^\s#]+)(?:\s+.*)?$")
_DOMAIN_RE = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\.?$")


# AdGuard scriptlet syntax:
#   example.com#%#//scriptlet('name', 'arg1')
#   example.com#@%#//scriptlet('name')
# uBO syntax:
#   example.com##+js(name, arg1)
#   example.com#@#+js(name, arg1)
_AG_SCRIPTLET_RE = re.compile(
    r"^(?P<domains>[^#]*?)"
    r"(?P<marker>#@?%#)"           # #%# or #@%#
    r"//scriptlet\((?P<args>.*)\)\s*$"
)


def _split_ag_args(s: str) -> list[str]:
    """Split AdGuard scriptlet args conservatively.

    AG uses quoted args like 'name', 'arg'. We keep it simple and safe:
    - split on commas at top level
    - strip surrounding whitespace
    - strip one layer of matching quotes (' or ")
    - unescape common escaped quotes minimally
    Returns empty list if parsing looks unsafe.
    """
    args: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    esc = False
    for ch in s:
        if esc:
            cur.append(ch)
            esc = False
            continue
        if ch == "\\":
            esc = True
            cur.append(ch)
            continue
        if quote:
            if ch == quote:
                quote = None
            cur.append(ch)
            continue
        if ch in ('"', "'"):
            quote = ch
            cur.append(ch)
            continue
        if ch == ",":
            args.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    if esc or quote:
        # unbalanced; unsafe to rewrite
        raise ValueError("unbalanced scriptlet args")
    tail = "".join(cur).strip()
    if tail or s.strip():
        args.append(tail)
    # normalize arg tokens
    out: list[str] = []
    for a in args:
        a = a.strip()
        if not a:
            continue
        if len(a) >= 2 and a[0] == a[-1] and a[0] in ('"', "'"):
            inner = a[1:-1]
            # unescape escaped quote of same kind and backslashes conservatively
            if a[0] == "'":
                inner = inner.replace("\\'", "'")
            else:
                inner = inner.replace('\\"', '"')
            inner = inner.replace("\\\\", "\\")
            a = inner
        out.append(a)
    return out


def _ubo_scriptlet(args: list[str]) -> str:
    # uBO scriptlet args are comma+space separated. If an arg contains ',' or
    # starts/ends with whitespace in a meaningful way, keep it as-is; uBO supports
    # quoted args in some cases, but safest is plain text when simple.
    def render(a: str) -> str:
        # Avoid breaking arg boundaries. If arg contains comma or leading/trailing spaces,
        # quote with single quotes and escape single quotes.
        if a == "" or "," in a or a != a.strip() or "'" in a or '"' in a:
            return "'" + a.replace("\\", "\\\\").replace("'", "\\'") + "'"
        return a
    return "+js(" + ", ".join(render(a) for a in args) + ")"


def _rewrite_adguard_scriptlet(text: str) -> tuple[str | None, dict | None]:
    m = _AG_SCRIPTLET_RE.match(text)
    if not m:
        return None, None
    domains = m.group("domains")
    marker = m.group("marker")
    raw_args = m.group("args")
    try:
        args = _split_ag_args(raw_args)
    except ValueError:
        return None, {"rewrite": "adguard_scriptlet", "applied": False, "reason": "unbalanced_args"}
    if not args:
        return None, {"rewrite": "adguard_scriptlet", "applied": False, "reason": "no_args"}
    ubo_marker = "#@#+" if marker.startswith("#@") else "##+"
    # uBO uses ##+js(...) / #@#+js(...)
    rewritten = f"{domains}{ubo_marker}js({', '.join(_render_ubo_arg(a) for a in args)})"
    return rewritten, {
        "rewrite": "adguard_scriptlet",
        "applied": True,
        "from_marker": marker,
        "to_marker": ubo_marker + "js(",
    }


def _render_ubo_arg(a: str) -> str:
    # Prefer unquoted when safe; uBO scriptlet parser accepts plain tokens.
    # Quote when ambiguous.
    if a == "":
        return "''"
    if re.fullmatch(r"[A-Za-z0-9_.\-:/%*]+", a):
        return a
    # contains spaces/commas/quotes/brackets etc: single-quote
    return "'" + a.replace("\\", "\\\\").replace("'", "\\'") + "'"


# AdGuard-specific option names that have no safe native-uBO equivalent rewrite in this tool.
# (report-only; keep rules intact)
_ADGUARD_SPECIFIC_OPTIONS = ("app", "stealth", "cookie", "hls", "jsonprune", "referrerpolicy")

# Network option alias rewrites (safe equivalents)
_NETWORK_OPTION_ALIASES = {
    "xmlhttprequest": "xhr",        # uBO supports both; xhr is canonical
    "third-party": "3p",
    "~third-party": "~3p",
    "first-party": "1p",
    "~first-party": "~1p",
    "document": "document",         # keep
    "doc": "document",              # AG alias; uBO understands document
}


def _rewrite_network_options(text: str) -> tuple[str | None, dict | None]:
    if "$" not in text or (text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text)))):
        return None, None
    left, sep, right = text.rpartition("$")
    if not right or not re.fullmatch(r"[~a-zA-Z0-9_.,|=*~!:/-]+", right):
        return None, None
    parts = [p.strip() for p in right.split(",") if p.strip()]
    if not parts:
        return None, None
    changed = False
    new_parts = []
    for p in parts:
        raw = p
        neg = raw.startswith("~")
        name = raw[1:] if neg else raw
        lname = name.lower()
        if "=" in lname:
            # handle name=value aliases only for simple names
            n, v = raw.split("=", 1)
            nl = n.strip().lower()
            alias = None
            if nl == "doc":
                alias = "document"
            if alias and alias != nl:
                new_parts.append(alias + "=" + v)
                changed = True
            else:
                new_parts.append(raw)
            continue
        key = ("~" if neg else "") + lname
        repl = _NETWORK_OPTION_ALIASES.get(key)
        if repl and repl != key:
            # preserve negation encoded in repl
            new_parts.append(repl)
            changed = True
        elif repl == key:
            # canonicalize case only when alias map explicitly confirms equivalence
            if raw != repl:
                new_parts.append(repl)
                changed = True
            else:
                new_parts.append(raw)
        else:
            new_parts.append(raw)
    if not changed:
        return None, None
    return left + "$" + ",".join(new_parts), {"rewrite": "network_option_alias", "applied": True}




def detect_adguard_leftovers(text: str) -> dict[str, bool]:
    """Detect AdGuard-specific syntax that remains after safe rewrites.

    Used by both rewrite and analyze so reporting stays consistent.
    """
    return {
        "adguard_scriptlet_unrewritten": bool(_AG_SCRIPTLET_RE.match(text)),
        "adguard_js_injection": ("#%#" in text and "//scriptlet(" not in text and "+js(" not in text),
        "adguard_html_filtering": ("$$" in text and not text.startswith("!")),
        "adguard_specific_option": bool(re.search(rf"(^|[, $])({'|'.join(_ADGUARD_SPECIFIC_OPTIONS)})=", text)),
    }


def detect_rewrite_candidates(text: str) -> dict[str, bool]:
    """Detect ABP/hosts/wildcard patterns that rewrite module can/could normalize.

    Report-only signals for analyze; helps validate rewrite coverage.
    """
    # hosts line candidate (in mixed ABP streams)
    hosts = bool(_HOSTS_LINE_RE.match(text.strip()))
    # redundant wildcard sequence in pattern portion
    pattern = text.rsplit("$", 1)[0] if "$" in text and not (text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text)))) else text
    redundant_wildcard = ("**" in pattern) and not _has_cosmetic_marker_like(text) and not (text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text))))
    # ABP legacy option aliases present
    abp_alias = False
    if "$" in text and not (text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text)))):
        _, _, right = text.rpartition("$")
        if right:
            toks = [p.strip().lower() for p in right.split(",") if p.strip()]
            abp_alias = any(t in {"doc", "xmlhttprequest", "third-party", "~third-party", "first-party", "~first-party"} for t in toks) or any(t.startswith("doc=") for t in toks)
    return {
        "hosts_line_candidate": hosts,
        "wildcard_redundant_sequence": redundant_wildcard,
        "abp_legacy_option_alias": abp_alias,
    }
def _rewrite_hosts_line(text: str) -> tuple[str | None, dict | None]:
    """Rewrite hosts-file style line to uBO/ABP network host rule.

    Safe conversion: hosts entry blocks a hostname. Canonical uBO form is ||host^.
    """
    m = _HOSTS_LINE_RE.match(text.strip())
    if not m:
        return None, None
    host = m.group("host").lower().rstrip('.')
    if host in {"localhost", "localhost.localdomain", "local", "broadcasthost", "ip6-localhost", "ip6-loopback"}:
        return None, {"rewrite": "hosts_line", "applied": False, "reason": "local_host"}
    if not _DOMAIN_RE.match(host):
        return None, None
    return f"||{host}^", {"rewrite": "hosts_line", "applied": True, "from": "hosts"}


def _rewrite_abp_legacy_option_aliases(text: str) -> tuple[str | None, dict | None]:
    """Rewrite legacy ABP option names to uBO-native/canonical aliases when equivalent.

    Only touches the option token names; never pattern/regex body.
    """
    # Reuse network option alias rewriting (already conservative).
    return _rewrite_network_options(text)


def _rewrite_wildcard_rule(text: str) -> tuple[str | None, dict | None]:
    """Normalize only provably-safe wildcard redundancies.

    We intentionally DO NOT remove/alter meaningful wildcards. For now this only
    collapses consecutive '*' characters outside regex network rules and outside
    cosmetic rules, which is semantically equivalent for URL pattern matching.
    """
    if not text or text.startswith("!") or _has_cosmetic_marker_like(text):
        return None, None
    if text.startswith("/") and (text.endswith("/") or bool(re.search(r"/\$[~a-zA-Z0-9_,=|.*:-]+$", text))):
        return None, None
    if "**" not in text:
        return None, None
    # don't touch option payload after $ except left side pattern; but easier split
    if "$" in text:
        pattern, opts = text.rsplit("$", 1)
    else:
        pattern, opts = text, None
    new_pattern = re.sub(r"\*{2,}", "*", pattern)
    if new_pattern == pattern:
        return None, None
    rewritten = new_pattern if opts is None else new_pattern + "$" + opts
    return rewritten, {"rewrite": "wildcard_collapse", "applied": True}


def _has_cosmetic_marker_like(text: str) -> bool:
    # cheap guard to avoid touching cosmetic rules in wildcard rewrite
    for m in ("#@%#", "#%#", "#@$?#", "#$?#", "#@?#", "#@#$#", "#@##", "#@#", "##+js(", "#@#+js(", "#$#", "#?#", "##"):
        idx = text.find(m)
        if idx > 0 and text[idx - 1] != ":":
            return True
        if idx == 0:
            return True
    return False


def rewrite_rule(rule: Rule) -> Rule:
    """Rewrite AdGuard/ABP/hosts/wildcard syntax to native uBO-safe canonical forms.

    Conservative by design: only mechanical, semantics-preserving rewrites.
    Unknown/unsupported syntax is left untouched and annotated in meta.
    """
    if rule.type in {RuleType.COMMENT, RuleType.METADATA, RuleType.DIRECTIVE, RuleType.EMPTY}:
        return rule

    text = rule.text
    rewrites: list[dict] = []

    # 1) AdGuard scriptlet -> uBO +js()
    rewritten, info = _rewrite_adguard_scriptlet(text)
    if info:
        rewrites.append(info)
    if rewritten:
        rule.meta.setdefault("original_before_rewrite", rule.text)
        text = rewritten
        rule.text = text

    # 3) ABP/uBO option alias normalization (safe)
    rewritten2, info2 = _rewrite_abp_legacy_option_aliases(text)
    if info2:
        rewrites.append(info2)
    if rewritten2:
        rule.meta.setdefault("original_before_rewrite", rule.text)
        text = rewritten2
        rule.text = text

    # 4) Wildcard-only safe cleanup (conservative)
    rewritten3, info3 = _rewrite_wildcard_rule(text)
    if info3:
        rewrites.append(info3)
    if rewritten3:
        rule.meta.setdefault("original_before_rewrite", rule.text)
        text = rewritten3
        rule.text = text

        # 3) Mark known AdGuard-only/unsupported syntaxes (no rewrite)
    flags = detect_adguard_leftovers(text)
    rule.meta.update({k: v for k, v in flags.items() if v})

    if rewrites:
        rule.meta["rewrites"] = rewrites
    return rule
