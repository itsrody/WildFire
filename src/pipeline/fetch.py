from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import httpx

from ..models import FetchResult, SourceConfig

USER_AGENT = "wildfire/0.1 (+https://github.com/itsrody/WildFire; uBO list builder)"


def _cache_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _meta_path(cache_dir: Path, key: str) -> Path:
    return cache_dir / f"{key}.meta.json"


def _body_path(cache_dir: Path, key: str) -> Path:
    return cache_dir / f"{key}.body.txt"


def cache_body_path(cache_dir: str | Path, url: str) -> Path:
    return _body_path(Path(cache_dir), _cache_key(url))


def _read_cache(cache_dir: Path, url: str) -> tuple[str | None, dict]:
    key = _cache_key(url)
    meta_p = _meta_path(cache_dir, key)
    body_p = _body_path(cache_dir, key)
    if not meta_p.exists() or not body_p.exists():
        return None, {}
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        body = body_p.read_text(encoding="utf-8")
        return body, meta
    except Exception:
        return None, {}


def _write_cache(cache_dir: Path, url: str, body: str, meta: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = _cache_key(url)
    _body_path(cache_dir, key).write_text(body, encoding="utf-8")
    _meta_path(cache_dir, key).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )


async def _fetch_one(
    client: httpx.AsyncClient,
    source: SourceConfig,
    cache_dir: Path,
    timeout: float,
    refresh: bool,
) -> FetchResult:
    cached_body, meta = (None, {}) if refresh else _read_cache(cache_dir, source.url)
    headers = {"User-Agent": USER_AGENT, "Accept": "text/plain, */*;q=0.1"}
    if not refresh:
        if meta.get("etag"):
            headers["If-None-Match"] = str(meta["etag"])
        if meta.get("last_modified"):
            headers["If-Modified-Since"] = str(meta["last_modified"])

    try:
        resp = await client.get(source.url, headers=headers, timeout=timeout)
    except Exception as e:
        if cached_body is not None:
            return FetchResult(
                source=source,
                url=source.url,
                status=200,
                text=cached_body,
                from_cache=True,
                etag=meta.get("etag"),
                last_modified=meta.get("last_modified"),
                fetched_at=str(meta.get("fetched_at") or ""),
                content_hash=str(meta.get("content_hash") or ""),
                error=f"fetch failed, used cache: {e}",
            )
        return FetchResult(
            source=source,
            url=source.url,
            status=0,
            text="",
            from_cache=False,
            fetched_at=_now(),
            error=str(e),
        )

    if resp.status_code == 304 and cached_body is not None:
        return FetchResult(
            source=source,
            url=source.url,
            status=304,
            text=cached_body,
            from_cache=True,
            etag=meta.get("etag") or resp.headers.get("etag"),
            last_modified=meta.get("last_modified") or resp.headers.get("last-modified"),
            fetched_at=str(meta.get("fetched_at") or ""),
            content_hash=str(meta.get("content_hash") or ""),
        )

    resp.raise_for_status()
    text = resp.text
    # normalize line endings for stable parsing
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    new_meta = {
        "url": source.url,
        "etag": resp.headers.get("etag"),
        "last_modified": resp.headers.get("last-modified"),
        "fetched_at": _now(),
        "content_hash": content_hash,
        "status": resp.status_code,
    }
    _write_cache(cache_dir, source.url, text, new_meta)
    return FetchResult(
        source=source,
        url=source.url,
        status=resp.status_code,
        text=text,
        from_cache=False,
        etag=new_meta["etag"],
        last_modified=new_meta["last_modified"],
        fetched_at=new_meta["fetched_at"],
        content_hash=content_hash,
    )


async def fetch_sources(
    sources: Iterable[SourceConfig],
    cache_dir: str | Path = ".cache/wildfire",
    concurrency: int = 6,
    timeout: float = 30.0,
    refresh: bool = False,
) -> list[FetchResult]:
    cache_path = Path(cache_dir)
    enabled = [s for s in sources if s.enabled]
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(follow_redirects=True, limits=limits) as client:

        async def run(source: SourceConfig) -> FetchResult:
            async with sem:
                return await _fetch_one(client, source, cache_path, timeout, refresh)

        results = await asyncio.gather(*(run(s) for s in enabled))
    # preserve manifest order
    return list(results)
