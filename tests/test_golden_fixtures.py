import sys, types, os, json
SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
for k in list(sys.modules):
    if k.startswith("wildfire"):
        pass
if "wildfire" not in sys.modules:
    pkg = types.ModuleType("wildfire"); pkg.__path__ = [SRC]; sys.modules["wildfire"] = pkg
    pipe = types.ModuleType("wildfire.pipeline"); pipe.__path__ = [os.path.join(SRC, "pipeline")]; sys.modules["wildfire.pipeline"] = pipe

from wildfire.models import FetchResult, SourceConfig, RuleType
from wildfire.pipeline.parse import parse_source
from wildfire.pipeline.classify import classify_rule
from wildfire.pipeline.normalize import normalize_rule

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def mk(text, kind="abp"):
    return FetchResult(source=SourceConfig(id="t", name="t", url="u", kind=kind), url="u", status=200, text=text, from_cache=False)


def load(name):
    return open(os.path.join(FIX, name), encoding="utf-8").read()


def test_abp_fixture_golden_invariants():
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(mk(load("abp_sample.txt")))]
    directives = [r.text for r in rules if r.type == RuleType.DIRECTIVE]
    assert directives == ["!#if env_firefox", "!#include included.txt", "!#endif"]
    by_type = {}
    for r in rules:
        if r.type == RuleType.EMPTY:
            continue
        by_type[r.type.value] = by_type.get(r.type.value, 0) + 1
    assert by_type["metadata"] == 3  # [Adblock Plus], Title, Version
    assert by_type["directive"] == 3
    assert by_type["network_block"] == 3
    assert by_type["network_allow"] == 1
    assert by_type["cosmetic_element"] == 1
    assert by_type["cosmetic_scriptlet"] == 1
    # semantic normalization preserved
    texts = [r.text for r in rules]
    assert "||ads.example.com^$script,third-party" in texts
    assert "@@||example.com/allowed.js$domain=example.com,script" in texts


def test_network_index_uses_token_locality():
    from wildfire.pipeline.index import index_rules
    from wildfire.pipeline.tokenize import tokenize_rule
    rules = []
    for text in [
        '||zzz.example.com/ads.js^$script',
        '||ads.other.net/tracker.js^$image',
        '||mmm.example.com/ads.js^$script',
    ]:
        r = parse_source(mk(text))[0]
        r = normalize_rule(classify_rule(r))
        r = tokenize_rule(r)
        rules.append(r)
    ordered, idx = index_rules(rules)
    assert [r.text for r in ordered] == [
        '||mmm.example.com/ads.js^$script',
        '||zzz.example.com/ads.js^$script',
        '||ads.other.net/tracker.js^$image',
    ]
    assert idx['network_block']['token_buckets'] == 2



def test_safe_hostname_lowercasing():
    text = "||ExAmPle.COM^$Script,Domain=Foo.COM|~Bar.Example.COM\n@@||ALLOWED.EXAMPLE.COM/path$Domain=Sub.Example.COM\n"
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(mk(text))]
    texts = [r.text for r in rules if r.text]
    assert "||example.com^$domain=foo.com|~bar.example.com,script" in texts
    assert "@@||allowed.example.com/path$domain=sub.example.com" in texts

def test_hosts_fixture_conversion():
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(mk(load("hosts_sample.txt"), kind="hosts"))]
    texts = [r.text for r in rules if r.type == RuleType.NETWORK_BLOCK]
    assert texts == ["||ads.example.com^", "||tracker.example.org^"]


def test_domains_fixture_conversion():
    rules = [normalize_rule(classify_rule(r)) for r in parse_source(mk(load("domains_sample.txt"), kind="domains"))]
    texts = [r.text for r in rules if r.type == RuleType.NETWORK_BLOCK]
    assert texts == ["||ads.example.net^", "||tracker.example.net^"]
