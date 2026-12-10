from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path

from .config import load_sources
from .models import RuleType, SourceConfig
from .pipeline.analyze import analyze
from .pipeline.classify import classify_rule
from .pipeline.dedupe import dedupe_rules
from .pipeline.emit import emit_list, emit_report, write_text
from .pipeline.fetch import fetch_sources
from .pipeline.index import index_rules
from .pipeline.normalize import normalize_rule
from .pipeline.parse import parse_source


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
) -> dict:
    sources = load_sources(config_path)
    fetch_results = await fetch_sources(
        sources, cache_dir=cache_dir, concurrency=concurrency, timeout=timeout, refresh=refresh
    )

    all_rules = []
    parse_stats: dict = {"sources": {}, "total_parsed": 0}
    for fr in fetch_results:
        parsed = parse_source(fr)
        # classify + normalize
        processed = []
        type_counts: dict[str, int] = {}
        for rule in parsed:
            rule = classify_rule(rule)
            rule = normalize_rule(rule)
            processed.append(rule)
            type_counts[rule.type.value] = type_counts.get(rule.type.value, 0) + 1
        all_rules.extend(processed)
        parse_stats["sources"][fr.source.id] = {
            "parsed": len(processed),
            "by_type": type_counts,
        }
        parse_stats["total_parsed"] += len(processed)

    # dedupe (drops comments/metadata/empties from body)
    unique_rules, dedupe_stats = dedupe_rules(all_rules)

    # analyze post-dedupe
    analysis = analyze(unique_rules, source_ids=[s.id for s in sources if s.enabled])

    # index/sort
    ordered_rules, index = index_rules(unique_rules)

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
    )

    write_text(out_path, list_text)
    write_text(report_path, report_text)

    return {
        "out": str(out_path),
        "report": str(report_path),
        "sources": len([s for s in sources if s.enabled]),
        "total_parsed": parse_stats["total_parsed"],
        "unique_rules": len(ordered_rules),
        "duplicates_removed": dedupe_stats["deduped_duplicates"],
        "index": index,
    }


def build_sync(**kwargs) -> dict:
    return asyncio.run(build(**kwargs))
