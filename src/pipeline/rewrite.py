from __future__ import annotations

import re

from ..models import Rule, RuleType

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
    if "$" not in text or text.startswith("/") and text.endswith("/"):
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
def rewrite_rule(rule: Rule) -> Rule:
    """Rewrite AdGuard-specific syntax to native uBO syntax when safely equivalent.

    Conservative by design: only mechanical, semantics-preserving rewrites.
    Unknown/unsupported AdGuard syntax is left untouched and annotated in meta.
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
        rule.meta["original_before_rewrite"] = text
        text = rewritten
        rule.text = text

    # 2) Network option aliases (safe)
    rewritten2, info2 = _rewrite_network_options(text)
    if info2:
        rewrites.append(info2)
    if rewritten2:
        rule.meta.setdefault("original_before_rewrite", rule.text)
        text = rewritten2
        rule.text = text

        # 3) Mark known AdGuard-only/unsupported syntaxes (no rewrite)
    flags = detect_adguard_leftovers(text)
    rule.meta.update({k: v for k, v in flags.items() if v})

    if rewrites:
        rule.meta["rewrites"] = rewrites
    return rule
