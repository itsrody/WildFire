from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..models import Rule, RuleType, SourceConfig
from .index import SECTION_ORDER, SECTION_TITLES


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _section_for(rule: Rule) -> RuleType:
    return rule.type if rule.type in SECTION_TITLES else RuleType.UNKNOWN


def emit_list(
    rules: list[Rule],
    *,
    sources: list[SourceConfig],
    title: str = "Wildfire Optimized Filter List",
    homepage: str = "",
    description: str = "Merged, deduplicated, and indexed filter list for uBlock Origin.",
    version: str | None = None,
) -> str:
    ver = version or datetime.now(timezone.utc).strftime("%Y.%m.%d.%H%M")
    enabled_sources = [s for s in sources if s.enabled]
    non_directives = [r for r in rules if r.type != RuleType.DIRECTIVE]
    total = len(non_directives)
    section_counts: dict[RuleType, int] = {}
    for r in non_directives:
        s = _section_for(r)
        section_counts[s] = section_counts.get(s, 0) + 1

    header = [
        "! Title: " + title,
        f"! Description: {description}",
        f"! Version: {ver}",
        f"! Last modified: {_now()}",
        "! Expires: 1 day (update frequency)",
        f"! Homepage: {homepage}" if homepage else "! Homepage: https://github.com/itsrody/WildFire",
        "! License: Mixed (see source lists)",
        f"! Sources: {len(enabled_sources)}",
        f"! Total rules: {total}",
        "!",
        "! This list is generated. Edit sources.yaml / generator config, not this file.",
        "! Source provenance is tracked in the build report.",
        "!",
    ]

    lines: list[str] = list(header)

    current: RuleType | None = None
    for rule in rules:
        if rule.type == RuleType.DIRECTIVE:
            # Structural preprocessor directive: emit as-is, do not force section markers around it.
            lines.append(rule.text)
            current = None
            continue
        section = _section_for(rule)
        if section != current:
            current = section
            sec_title = SECTION_TITLES.get(section, section.value)
            count = section_counts.get(section, 0)
            lines.append("")
            lines.append(f"! ===== {sec_title} ({count}) =====")
        lines.append(rule.text)

    lines.append("")
    lines.append("! === End of list ===")
    return "\n".join(lines) + "\n"


def emit_report(
    *,
    sources: list[SourceConfig],
    fetch_results: list[dict],
    parse_stats: dict,
    dedupe_stats: dict,
    analysis: dict,
    index: dict,
    output_path: str,
    verification: dict | None = None,
    provenance: dict | None = None,
    rewrite: dict | None = None,
    tokenization: dict | None = None,
) -> str:
    report = {
        "generated_at": _now(),
        "generator": "wildfire",
        "output": output_path,
        "sources": [
            {
                "id": s.id,
                "name": s.name,
                "url": s.url,
                "kind": s.kind,
                "category": s.category,
                "enabled": s.enabled,
                "homepage": s.homepage,
                "license": s.license,
            }
            for s in sources
        ],
        "fetch": fetch_results,
        "parse": parse_stats,
        "dedupe": dedupe_stats,
        "analysis": analysis,
        "index": index,
    }
    if verification is not None:
        report["verification"] = verification
    if provenance is not None:
        report["provenance"] = provenance
    if rewrite is not None:
        report["rewrite"] = rewrite
    if tokenization is not None:
        report["tokenization"] = tokenization
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


def write_text(path: str | Path, content: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
