from __future__ import annotations

import re

from ..models import FetchResult, Rule, RuleType


def _is_hosts_line(line: str) -> bool:
    # hosts: "0.0.0.0 domain" or "127.0.0.1 domain"
    parts = line.split()
    return len(parts) >= 2 and parts[0] in {"0.0.0.0", "127.0.0.1", "::", "::1"}


def _hosts_to_rule(line: str) -> str | None:
    parts = line.split()
    if len(parts) < 2:
        return None
    domain = parts[1].strip().lower()
    if not domain or domain in {"localhost", "localhost.localdomain", "local", "broadcasthost"}:
        return None
    # convert to ABP-style domain block; safe and widely supported by uBO
    return f"||{domain}^"


def parse_source(result: FetchResult) -> list[Rule]:
    rules: list[Rule] = []
    kind = (result.source.kind or "abp").lower()
    for raw in result.text.split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            rules.append(
                Rule(raw=raw, text="", type=RuleType.EMPTY, source_id=result.source.id,
                     category=result.source.category)
            )
            continue

        if kind == "hosts":
            if stripped.startswith("#") or stripped.startswith("!"):
                rtype = RuleType.METADATA if stripped.startswith(("#!", "!")) and ":" in stripped else RuleType.COMMENT
                if stripped.startswith("!"):
                    meta_prefixes = ("! Title:", "! Description:", "! Version:", "! Last modified:", "! Expires:",
                                     "! Homepage:", "! License:", "! Author:", "! Redirect:", "! Diff-Path:", "! Checksum:")
                    rtype = RuleType.METADATA if any(stripped.startswith(p) for p in meta_prefixes) else RuleType.COMMENT
                rules.append(Rule(raw=raw, text=stripped, type=rtype, source_id=result.source.id,
                                  category=result.source.category))
                continue
            if _is_hosts_line(stripped):
                converted = _hosts_to_rule(stripped)
                if converted:
                    rules.append(
                        Rule(
                            raw=raw,
                            text=converted,
                            type=RuleType.NETWORK_BLOCK,
                            source_id=result.source.id,
                            category=result.source.category,
                            meta={"converted_from": "hosts", "original": stripped},
                        )
                    )
                continue
            # fallthrough: maybe it's already an ABP rule inside a hosts file
            rules.append(Rule(raw=raw, text=stripped, type=RuleType.UNKNOWN, source_id=result.source.id,
                              category=result.source.category))
            continue

        if kind == "domains":
            if stripped.startswith("!") or stripped.startswith("#"):
                rtype = RuleType.METADATA if stripped.startswith("!") and ":" in stripped else RuleType.COMMENT
                rules.append(Rule(raw=raw, text=stripped, type=rtype, source_id=result.source.id,
                                  category=result.source.category))
                continue
            # domains-only list: one domain per line
            domain = stripped.lower()
            rules.append(
                Rule(
                    raw=raw,
                    text=f"||{domain}^",
                    type=RuleType.NETWORK_BLOCK,
                    source_id=result.source.id,
                    category=result.source.category,
                    meta={"converted_from": "domains", "original": stripped},
                )
            )
            continue

        # abp / ubo
        if stripped.startswith("!"):
            # pre-parsing directives are structural and must be preserved in order.
            # Treat all !# lines as directives to avoid moving/merging them.
            if stripped.startswith("!#"):
                rules.append(
                    Rule(
                        raw=raw,
                        text=stripped,
                        type=RuleType.DIRECTIVE,
                        source_id=result.source.id,
                        category=result.source.category,
                    )
                )
                continue
            meta_prefixes = (
                "! Title:", "! Description:", "! Version:", "! Last modified:", "! Expires:",
                "! Homepage:", "! License:", "! Author:", "! Redirect:",
                "! Diff-Path:", "! Checksum:", "! URL:", "! Syntax:",
            )
            if any(stripped.startswith(p) for p in meta_prefixes):
                rtype = RuleType.METADATA
            else:
                rtype = RuleType.COMMENT
            rules.append(Rule(raw=raw, text=stripped, type=rtype, source_id=result.source.id,
                              category=result.source.category))
            continue

        if stripped.startswith("[") and stripped.endswith("]"):
            # [Adblock Plus ...] header
            rules.append(Rule(raw=raw, text=stripped, type=RuleType.METADATA, source_id=result.source.id,
                              category=result.source.category))
            continue

        rules.append(
            Rule(
                raw=raw,
                text=stripped,
                type=RuleType.UNKNOWN,  # classified/normalized later
                source_id=result.source.id,
                category=result.source.category,
            )
        )
    return rules
