import sys, types, os
# make src importable as wildfire package for tests without install
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if "wildfire" not in sys.modules:
    pkg = types.ModuleType("wildfire")
    pkg.__path__ = [SRC]
    sys.modules["wildfire"] = pkg
    pipe = types.ModuleType("wildfire.pipeline")
    pipe.__path__ = [os.path.join(SRC, "pipeline")]
    sys.modules["wildfire.pipeline"] = pipe

from wildfire.models import FetchResult, SourceConfig, RuleType
from wildfire.pipeline.parse import parse_source
from wildfire.pipeline.classify import classify_rule
from wildfire.pipeline.normalize import normalize_rule
from wildfire.pipeline.dedupe import dedupe_rules
from wildfire.pipeline.index import index_rules
from wildfire.pipeline.rewrite import rewrite_rule
from wildfire.pipeline.tokenize import tokenize_rule


def make_result(text: str, kind: str = "abp", sid: str = "t") -> FetchResult:
    return FetchResult(
        source=SourceConfig(id=sid, name=sid, url="https://example.com/list.txt", kind=kind),
        url="https://example.com/list.txt",
        status=200,
        text=text,
        from_cache=False,
    )


def test_parse_abp_basic():
    text = "[Adblock Plus 2.0]\n! Title: X\n||example.com^\n@@||example.com/ok^\nexample.com##.ad\n"
    rules = parse_source(make_result(text))
    # header, title, block, allow, cosmetic
    types = [r.type for r in rules if r.type != RuleType.EMPTY]
    assert RuleType.METADATA in types
    assert RuleType.UNKNOWN in types  # not classified yet


def test_classify_network_and_cosmetic():
    text = "||ads.example.com^\n@@||ads.example.com/allow^\nexample.com##.ad\nexample.com##+js(noop)\n"
    rules = [classify_rule(r) for r in parse_source(make_result(text))]
    by_text = {r.text: r.type for r in rules if r.text}
    assert by_text["||ads.example.com^"] == RuleType.NETWORK_BLOCK
    assert by_text["@@||ads.example.com/allow^"] == RuleType.NETWORK_ALLOW
    assert by_text["example.com##.ad"] == RuleType.COSMETIC_ELEMENT
    assert by_text["example.com##+js(noop)"] == RuleType.COSMETIC_SCRIPTLET


def test_normalize_network_options_sorted():
    text = "||example.com^$script,third-party,domain=foo.com\n"
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(make_result(text))]
    r = [x for x in rules if x.text][0]
    assert r.text == "||example.com^$domain=foo.com,script,third-party"


def test_hosts_conversion():
    text = "# comment\n0.0.0.0 ads.example.com\n0.0.0.0 tracker.example.org\n127.0.0.1 localhost\n"
    rules = [classify_rule(normalize_rule(r)) for r in parse_source(make_result(text, kind="hosts"))]
    texts = [r.text for r in rules if r.type == RuleType.NETWORK_BLOCK]
    assert "||ads.example.com^" in texts
    assert "||tracker.example.org^" in texts
    assert not any("localhost" in t for t in texts)


def test_domains_conversion():
    text = "ads.example.com\ntracker.example.org\n"
    rules = [classify_rule(normalize_rule(r)) for r in parse_source(make_result(text, kind="domains"))]
    texts = [r.text for r in rules if r.type == RuleType.NETWORK_BLOCK]
    assert texts == ["||ads.example.com^", "||tracker.example.org^"]


def test_dedupe_preserves_provenance():
    t1 = "||ads.example.com^\n||tracker.example.org^\n"
    t2 = "||ads.example.com^\n||other.example.org^\n"
    rules = []
    for sid, text in [("a", t1), ("b", t2)]:
        for r in parse_source(make_result(text, sid=sid)):
            rules.append(normalize_rule(classify_rule(r)))
    unique, stats = dedupe_rules(rules)
    assert stats["deduped_duplicates"] == 1
    assert stats["unique_rules"] == 3
    ad = [r for r in unique if r.text == "||ads.example.com^"][0]
    assert ad.origin_sources == ["a", "b"]


def test_index_sorts_deterministically():
    text = "||z.example.com^\n||a.example.com^\n||m.example.com^\n"
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(make_result(text))]
    unique, _ = dedupe_rules(rules)
    ordered, index = index_rules(unique)
    texts = [r.text for r in ordered]
    assert texts == ["||a.example.com^", "||m.example.com^", "||z.example.com^"]
    assert index["network_block"]["count"] == 3

def test_directives_preserved_as_directive_type():
    text = "!#if env_firefox\n||a.example^\n!#endif\n"
    rules = [classify_rule(normalize_rule(r)) for r in parse_source(make_result(text))]
    types = [r.type for r in rules if r.text]
    assert types[0] == RuleType.DIRECTIVE
    assert types[-1] == RuleType.DIRECTIVE


def test_path_network_patterns_classified():
    text = "/wp-content/plugins/foo/*\n@@/allowed/path.js$script\n&ii=fingerprintjs-pro-react\n"
    rules = [classify_rule(normalize_rule(r)) for r in parse_source(make_result(text))]
    by_text = {r.text: r.type for r in rules if r.text}
    assert by_text["/wp-content/plugins/foo/*"] == RuleType.NETWORK_BLOCK
    assert by_text["@@/allowed/path.js$script"] == RuleType.NETWORK_ALLOW
    assert by_text["&ii=fingerprintjs-pro-react"] == RuleType.NETWORK_BLOCK

def test_adguard_scriptlet_rewrite_to_ubo():
    text = "example.com#%#//scriptlet('abort-on-property-read', 'ads')\nexample.com#@%#//scriptlet('abort-on-property-read', 'ads')\n"
    rules = []
    for r in parse_source(make_result(text)):
        r = classify_rule(r)
        r = rewrite_rule(r)
        r = classify_rule(r)
        r = normalize_rule(r)
        rules.append(r)
    by_text = {r.text: r for r in rules if r.text}
    assert "example.com##+js(abort-on-property-read, ads)" in by_text
    assert "example.com#@#+js(abort-on-property-read, ads)" in by_text
    assert by_text["example.com##+js(abort-on-property-read, ads)"].type == RuleType.COSMETIC_SCRIPTLET
    assert by_text["example.com#@#+js(abort-on-property-read, ads)"].type == RuleType.COSMETIC_SCRIPTLET


def test_adguard_network_option_alias_rewrite():
    text = "||example.com^$xmlhttprequest,third-party\n@@||example.com^$doc\n"
    rules = []
    for r in parse_source(make_result(text)):
        r = classify_rule(r)
        r = rewrite_rule(r)
        r = classify_rule(r)
        r = normalize_rule(r)
        rules.append(r)
    texts = [r.text for r in rules if r.text]
    assert "||example.com^$3p,xhr" in texts
    assert "@@||example.com^$document" in texts


def test_adguard_non_scriptlet_js_injection_marked_unknown():
    text = "example.com#%#window.foo = 1;\n"
    r = parse_source(make_result(text))[0]
    r = classify_rule(r)
    r = rewrite_rule(r)
    r = normalize_rule(r)
    assert r.type == RuleType.UNKNOWN
    assert r.meta.get("adguard_js_injection") is True

def test_hosts_line_detected_but_not_auto_activated_in_abp_stream():
    # Converting unknown hosts-like lines in ABP streams can activate inert content; keep report-only.
    text = "0.0.0.0 ads.example.com\n127.0.0.1 tracker.example.org # comment\n"
    rules = []
    for r in parse_source(make_result(text, kind='abp')):
        r = classify_rule(r)
        r = rewrite_rule(r)
        r = classify_rule(r)
        r = normalize_rule(r)
        rules.append(r)
    by = {r.text: r for r in rules if r.text}
    assert "0.0.0.0 ads.example.com" in by
    assert by["0.0.0.0 ads.example.com"].type == RuleType.UNKNOWN
    # hosts-kind parsing still converts (parser responsibility)
    hosts = [classify_rule(normalize_rule(x)) for x in parse_source(make_result("0.0.0.0 ads.example.com\n", kind='hosts'))]
    assert any(r.text == "||ads.example.com^" for r in hosts)


def test_wildcard_collapse_rewrite_safe():
    text = "||example.com/**/ads/*.js^$script,third-party\n"
    r = parse_source(make_result(text))[0]
    r = classify_rule(r)
    r = rewrite_rule(r)
    r = classify_rule(r)
    r = normalize_rule(r)
    assert r.text == "||example.com/*/ads/*.js^$3p,script"
    assert r.meta.get('wildcard') is True

def test_network_rule_tokenization_metadata():
    text = "||ads.example.com/path/track.js^$script,3p\n"
    r = parse_source(make_result(text))[0]
    r = classify_rule(r)
    r = normalize_rule(r)
    r = tokenize_rule(r)
    assert r.meta.get('tokenizable') is True
    assert 'example' in (r.meta.get('tokens') or [])
    assert r.meta.get('primary_token')

def test_procedural_cosmetic_formatting_is_conservative():
    text = "Example.com, Foo.com#?#div:has-text  (  Ad  ) > span:upward ( 2 )\n"
    r = parse_source(make_result(text))[0]
    r = classify_rule(r)
    r = normalize_rule(r)
    # domain separator trimmed, procedural operator spacing normalized, inner arg spacing preserved
    assert r.text.startswith("Example.com,Foo.com#?#")
    assert ":has-text(" in r.text
    assert ":upward(" in r.text
    assert "(  Ad  )" in r.text
    assert "( 2 )" in r.text


def test_abp_option_aliases_rewritten():
    text = "@@||example.com^$xmlhttprequest,first-party\n"
    r = parse_source(make_result(text))[0]
    r = classify_rule(r)
    r = rewrite_rule(r)
    r = classify_rule(r)
    r = normalize_rule(r)
    assert r.text == "@@||example.com^$1p,xhr"


from wildfire.pipeline.analyze import analyze


def test_analyze_reports_near_collisions_and_redundant_exceptions():
    rules = []
    for text, sid in [
        ("||ex.com^$script", "a"),
        ("||ex.com^$image", "a"),
        ("@@||other.com^$script", "b"),
    ]:
        res = make_result(text, sid=sid)
        for r in parse_source(res):
            rules.append(normalize_rule(classify_rule(r)))
    unique, _ = dedupe_rules(rules)
    report = analyze(unique)
    assert report["near_collision_count"] >= 1
    assert report["redundant_exception_candidate_count"] >= 1
    assert "lint" in report
    assert report["lint"]["exception_rules"] >= 1
