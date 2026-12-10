from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .models import SourceConfig


class ConfigError(ValueError):
    pass


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ConfigError(f"expected boolean, got {value!r}")


def load_sources(path: str | Path) -> list[SourceConfig]:
    p = Path(path)
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ConfigError("config root must be a mapping")
    defaults = data.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ConfigError("defaults must be a mapping")
    raw_sources = data.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ConfigError("config must contain a non-empty 'sources' list")

    sources: list[SourceConfig] = []
    seen: set[str] = set()
    for i, item in enumerate(raw_sources):
        if not isinstance(item, dict):
            raise ConfigError(f"source #{i} must be a mapping")
        sid = str(item.get("id") or "").strip()
        url = str(item.get("url") or "").strip()
        name = str(item.get("name") or sid).strip()
        if not sid:
            raise ConfigError(f"source #{i} missing 'id'")
        if not url:
            raise ConfigError(f"source '{sid}' missing 'url'")
        if sid in seen:
            raise ConfigError(f"duplicate source id '{sid}'")
        seen.add(sid)
        enabled = _as_bool(item.get("enabled"), _as_bool(defaults.get("enabled"), True))
        sources.append(
            SourceConfig(
                id=sid,
                name=name,
                url=url,
                kind=str(item.get("kind") or "abp").strip().lower(),
                category=str(item.get("category") or "other").strip().lower(),
                trust=str(item.get("trust") or "medium").strip().lower(),
                homepage=str(item.get("homepage") or "").strip(),
                enabled=enabled,
                license=str(item.get("license") or "").strip(),
            )
        )
    return sources
