from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .config import load_sources
from .models import RuleType, SourceConfig
from .pipeline.analyze import analyze
from .pipeline.classify import classify_rule
from .pipeline.dedupe import dedupe_rules
from .pipeline.emit import emit_list, emit_report, write_text
from .pipeline.fetch import fetch_sources, cache_body_path
from .pipeline.index import index_rules
from .pipeline.normalize import normalize_rule
from .pipeline.parse import parse_source
from .pipeline.rewrite import rewrite_rule
from .pipeline.tokenize import tokenize_rule


def _fetch_result_meta(r) -> dict:
    return {
        "source_id": r.source.id,
        "name": r.source.name,
        "url": r.url,
        "status": r.status,
        "from_cache": r.from_cache,
        "fetched_at": r.fetched_at,
        "content_hash": r.content_hash,
        "etag": r.etag,
        "last_modified": r.last_modified,
        "bytes": len(r.text.encode("utf-8")),
        "lines": r.text.count("\n") + (1 if r.text and not r.text.endswith("\n") else 0),
        "error": r.error,
    }


async def build(
    *,
    config_path: str | Path,
    out_path: str | Path = "dist/filter.txt",
    report_path: str | Path = "dist/report.json",
    cache_dir: str | Path = ".cache/wildfire",
    refresh: bool = False,
    concurrency: int = 6,
    timeout: float = 30.0,
    title: str = "Wildfire Optimized Filter List",
    homepage: str = "",
    provenance_out_path: str | Path | None = None,
) -> dict:
    sources = load_sources(config_path)
    fetch_results = await fetch_sources(
        sources, cache_dir=cache_dir, concurrency=concurrency, timeout=timeout, refresh=refresh
    )

    all_rules = []
    parse_stats: dict = {"sources": {}, "total_parsed": 0}
    rewrite_stats = {"rules_rewritten": 0, "rewrites_by_kind": {}, "examples": []}
    for fr in fetch_results:
        parsed = parse_source(fr)
        # classify + rewrite (safe) + reclassify + normalize + tokenize
        processed = []
        type_counts: dict[str, int] = {}
        for rule in parsed:
            rule = classify_rule(rule)
            rule = rewrite_rule(rule)
            if rule.meta.get("rewrites"):
                rewrite_stats["rules_rewritten"] += 1
                for rw in rule.meta["rewrites"]:
                    if rw.get("applied"):
                        k = rw.get("rewrite", "unknown")
                        rewrite_stats["rewrites_by_kind"][k] = rewrite_stats["rewrites_by_kind"].get(k, 0) + 1
                if len(rewrite_stats["examples"]) < 50:
                    rewrite_stats["examples"].append({
                        "source": rule.source_id,
                        "from": rule.meta.get("original_before_rewrite", ""),
                        "to": rule.text,
                        "rewrites": rule.meta.get("rewrites", []),
                    })
                # reclassify after syntax rewrite
                rule = classify_rule(rule)
            rule = normalize_rule(rule)
            rule = tokenize_rule(rule)
            processed.append(rule)
            type_counts[rule.type.value] = type_counts.get(rule.type.value, 0) + 1
        all_rules.extend(processed)
        parse_stats["sources"][fr.source.id] = {
            "parsed": len(processed),
            "by_type": type_counts,
        }
        parse_stats["total_parsed"] += len(processed)

    # process in structural segments: directives split segments and must remain in place.
    ordered_rules = []
    index: dict = {}
    dedupe_stats = {
        "input_rules": len(all_rules),
        "deduped_duplicates": 0,
        "unique_rules": 0,
        "directives_kept": 0,
        "duplicates_by_type": {},
        "collapsed_examples": [],
    }
    segment: list = []

    seen_keys: dict = {}
    if_depth = 0

    def flush_segment(sort_segment: bool, allow_global_dedupe: bool) -> None:
        nonlocal segment, ordered_rules, index, dedupe_stats
        if not segment:
            return
        # Only dedupe globally outside conditional blocks. Inside !#if blocks, preserve
        # order and avoid cross-boundary dedupe that could change conditional semantics.
        if allow_global_dedupe:
            unique, stats = dedupe_rules(segment, seen=seen_keys)
        else:
            unique, stats = dedupe_rules(segment, seen=None)
        if sort_segment:
            seg_ordered, seg_index = index_rules(unique)
        else:
            seg_ordered = unique
            seg_index = {}
            for r in unique:
                k = r.type.value
                seg_index.setdefault(k, {"title": k, "count": 0, "domains": 0})
                seg_index[k]["count"] += 1
        ordered_rules.extend(seg_ordered)
        for k, v in seg_index.items():
            if k not in index:
                index[k] = {"title": v.get("title", k), "count": 0, "domains": 0}
            index[k]["count"] += v.get("count", 0)
            index[k]["domains"] = index[k].get("domains", 0) + v.get("domains", 0)
        for k in ("deduped_duplicates", "unique_rules", "directives_kept"):
            dedupe_stats[k] += stats.get(k, 0)
        for tname, n in (stats.get("duplicates_by_type") or {}).items():
            dedupe_stats["duplicates_by_type"][tname] = dedupe_stats["duplicates_by_type"].get(tname, 0) + n
        if len(dedupe_stats["collapsed_examples"]) < 50:
            remaining = 50 - len(dedupe_stats["collapsed_examples"])
            dedupe_stats["collapsed_examples"].extend((stats.get("collapsed_examples") or [])[:remaining])
        segment = []

    for rule in all_rules:
        if rule.type == RuleType.DIRECTIVE:
            # Flush current segment with policy based on current context.
            flush_segment(sort_segment=(if_depth == 0), allow_global_dedupe=(if_depth == 0))
            d = rule
            d.origin_sources = [d.source_id]
            ordered_rules.append(d)
            dedupe_stats["directives_kept"] += 1
            index.setdefault("directive", {"title": "Preprocessor directives", "count": 0, "domains": 0})
            index["directive"]["count"] += 1
            text = d.text.strip().lower()
            if text.startswith("!#if"):
                if_depth += 1
            elif text.startswith("!#endif") and if_depth > 0:
                if_depth -= 1
            # !#else / !#include do not alter nesting depth
            continue
        segment.append(rule)
    flush_segment(sort_segment=(if_depth == 0), allow_global_dedupe=(if_depth == 0))

    # analyze post-dedupe/ordering (excluding directives/comments/meta already dropped)
    non_directive = [r for r in ordered_rules if r.type != RuleType.DIRECTIVE]
    analysis = analyze(non_directive,
                       source_ids=[s.id for s in sources if s.enabled])

    # tokenization summary for onBeforeRequest-style dispatch readiness
    net_rules = [r for r in non_directive if r.type in {RuleType.NETWORK_BLOCK, RuleType.NETWORK_ALLOW}]
    tokenized_count = 0
    untokenized_examples: list[str] = []
    token_bucket_sizes: dict[str, int] = {}
    badfilter_count = 0
    important_count = 0
    redirectish_count = 0
    removeparam_count = 0
    regex_count = 0
    for r in net_rules:
        if r.meta.get("tokenizable"):
            tokenized_count += 1
            pt = r.meta.get("primary_token")
            if pt:
                token_bucket_sizes[pt] = token_bucket_sizes.get(pt, 0) + 1
        elif len(untokenized_examples) < 20:
            untokenized_examples.append(r.text)
        t = r.text.lower()
        if "$" in t:
            opts = t.split("$", 1)[1]
            if "badfilter" in opts:
                badfilter_count += 1
            if "important" in opts:
                important_count += 1
            if "redirect=" in opts or "redirect-rule=" in opts:
                redirectish_count += 1
            if "removeparam" in opts:
                removeparam_count += 1
        if r.meta.get("regex"):
            regex_count += 1
    top_buckets = sorted(token_bucket_sizes.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    untokenized_count = len(net_rules) - tokenized_count
    tokenization = {
        "network_rules": len(net_rules),
        "tokenizable_network_rules": tokenized_count,
        "untokenizable_network_rules": untokenized_count,
        "tokenizable_pct": round((tokenized_count / len(net_rules) * 100), 2) if net_rules else 100.0,
        "untokenizable_examples": untokenized_examples,
        "top_primary_token_buckets": [{"token": k, "count": v} for k, v in top_buckets],
        "bucket_histogram": {
            "1": sum(1 for v in token_bucket_sizes.values() if v == 1),
            "2_10": sum(1 for v in token_bucket_sizes.values() if 2 <= v <= 10),
            "11_100": sum(1 for v in token_bucket_sizes.values() if 11 <= v <= 100),
            "101_1000": sum(1 for v in token_bucket_sizes.values() if 101 <= v <= 1000),
            "1001_plus": sum(1 for v in token_bucket_sizes.values() if v >= 1001),
        },
        "modifier_hotspots": {
            "badfilter": badfilter_count,
            "important": important_count,
            "redirect_or_redirect_rule": redirectish_count,
            "removeparam": removeparam_count,
            "regex": regex_count,
        },
    }

    # emit
    list_text = emit_list(
        ordered_rules,
        sources=sources,
        title=title,
        homepage=homepage,
        version=None,
    )
    report_text = emit_report(
        sources=sources,
        fetch_results=[_fetch_result_meta(r) for r in fetch_results],
        parse_stats=parse_stats,
        dedupe_stats=dedupe_stats,
        analysis=analysis,
        index=index,
        output_path=str(out_path),
        verification=None,
        provenance={
            "note": "Per-rule provenance is retained in-memory during build (origin_sources). Report includes aggregate counts and dedupe samples; full per-rule map can be added as a future artifact.",
            "kept_rule_count": len(non_directive),
            "directives_preserved": dedupe_stats.get("directives_kept", 0),
        },
        rewrite=rewrite_stats,
        tokenization=tokenization,
    )

    provenance_out = None
    if provenance_out_path:
        provenance_out = str(provenance_out_path)
        p = Path(provenance_out)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as f:
            for r in non_directive:
                f.write(json.dumps({
                    "type": r.type.value,
                    "text": r.text,
                    "key": r.key,
                    "origin_sources": r.origin_sources or [r.source_id],
                    "category": r.category,
                }, ensure_ascii=False) + "\n")

    # patch report with provenance artifact path if emitted
    if provenance_out:
        rep = json.loads(report_text)
        rep.setdefault("provenance", {})["artifact"] = provenance_out
        rep["provenance"]["artifact_format"] = "jsonl"
        report_text = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"

    write_text(out_path, list_text)
    write_text(report_path, report_text)
    result = {
        "out": str(out_path),
        "report": str(report_path),
        "sources": len([s for s in sources if s.enabled]),
        "total_parsed": parse_stats["total_parsed"],
        "unique_rules": len(non_directive),
        "directives_preserved": dedupe_stats.get("directives_kept", 0),
        "duplicates_removed": dedupe_stats["deduped_duplicates"],
        "rewrites_applied": rewrite_stats.get("rules_rewritten", 0),
        "index": index,
        "baseline_cache_files": [str(cache_body_path(cache_dir, s.url)) for s in sources if s.enabled],
    }
    if provenance_out:
        result["provenance"] = provenance_out
    return result


def build_sync(**kwargs) -> dict:
    return asyncio.run(build(**kwargs))
