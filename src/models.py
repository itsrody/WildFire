from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RuleType(str, Enum):
    NETWORK_BLOCK = "network_block"
    NETWORK_ALLOW = "network_allow"
    COSMETIC_ELEMENT = "cosmetic_element"
    COSMETIC_SCRIPTLET = "cosmetic_scriptlet"
    DIRECTIVE = "directive"  # !#if / !#else / !#endif / !#include (structural, must preserve order)
    COMMENT = "comment"
    METADATA = "metadata"
    EMPTY = "empty"
    INVALID = "invalid"
    UNKNOWN = "unknown"


@dataclass(slots=True)
class SourceConfig:
    id: str
    name: str
    url: str
    kind: str = "abp"  # abp | hosts | domains
    category: str = "other"
    trust: str = "medium"
    homepage: str = ""
    enabled: bool = True
    license: str = ""


@dataclass(slots=True)
class FetchResult:
    source: SourceConfig
    url: str
    status: int
    text: str
    from_cache: bool
    etag: str | None = None
    last_modified: str | None = None
    fetched_at: str = ""
    content_hash: str = ""
    error: str | None = None


@dataclass(slots=True)
class Rule:
    raw: str
    text: str
    type: RuleType
    source_id: str
    category: str = "other"
    key: str = ""  # canonical dedupe key
    origin_sources: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def provenance(self) -> list[str]:
        return self.origin_sources or [self.source_id]
