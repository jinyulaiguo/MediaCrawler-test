# -*- coding: utf-8 -*-
"""App Store API 采集器：基于 iTunes Search/Lookup 与 Customer Reviews RSS 拉取竞品差评并降噪落盘。"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
import random
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import httpx

import config
from store import appstore as appstore_store
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import crawler_type_var, source_keyword_var

_ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
_ITUNES_LOOKUP_URL = "https://itunes.apple.com/lookup"
_ITUNES_RSS_URL = "https://itunes.apple.com/{country}/rss/customerreviews/page={page}/id={app_id}/sortby={sort_by}/json"

_ID_IN_URL_RE = re.compile(r"(?:id|^)(\d{5,15})(?:\D|$)")
_COUNTRY_IN_URL_RE = re.compile(r"apps\.apple\.com/([a-z]{2})/", re.IGNORECASE)

_RATING_FILTER_MAP: Dict[str, Set[int]] = {
    "1_3": {1, 2, 3},
    "1_2": {1, 2},
    "1": {1},
    "all": {1, 2, 3, 4, 5},
}


@dataclass
class AppStoreAgentConfig:
    mode: str = "search"  # "search" | "detail"
    keywords: List[str] = field(default_factory=list)
    specified_ids: List[str] = field(default_factory=list)
    country: str = "us"
    rating_filter: str = "1_3"
    sort_by: str = "mostrecent"  # "mostrecent" | "mosthelpful"
    min_content_len: int = 10
    max_apps_per_keyword: int = 5
    max_notes: int = 50
    max_pages_per_app: int = 10
    save_option: str = "jsonl"
    min_delay_sec: float = 0.3
    max_delay_sec: float = 1.0


@dataclass
class AppStoreAgentReport:
    status: str
    keywords_processed: int = 0
    apps_processed: int = 0
    reviews_saved: int = 0
    skipped_existing: int = 0
    skipped_filtered: int = 0
    review_ids: List[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_app_target(raw: str, default_country: str = "us") -> Tuple[str, str]:
    """Extract (app_id, country) from an App Store URL or raw App ID."""
    text = (raw or "").strip()
    if not text:
        return "", default_country.lower()
    country = default_country.lower()
    cm = _COUNTRY_IN_URL_RE.search(text)
    if cm:
        country = cm.group(1).lower()
    if text.isdigit():
        return text, country
    im = _ID_IN_URL_RE.search(text)
    return (im.group(1), country) if im else ("", country)


def parse_rating_set(rating_filter: str) -> Set[int]:
    return _RATING_FILTER_MAP.get((rating_filter or "1_3").strip().lower(), {1, 2, 3})


def _label(node: Any) -> str:
    if isinstance(node, dict):
        return str(node.get("label") or "").strip()
    return str(node or "").strip()


def normalize_rss_entry(
    entry: Dict[str, Any],
    app_meta: Dict[str, Any],
    country: str,
) -> Optional[Dict[str, Any]]:
    """Parse one Apple RSS review entry; returns None if entry is app metadata or lacks rating."""
    if not isinstance(entry, dict) or "im:rating" not in entry:
        return None
    review_id = _label(entry.get("id"))
    if not review_id:
        return None
    try:
        rating = int(_label(entry.get("im:rating")))
    except ValueError:
        return None

    author_node = entry.get("author") or {}
    author = _label(author_node.get("name")) if isinstance(author_node, dict) else ""
    app_id = str(app_meta.get("trackId") or app_meta.get("app_id") or "")

    return {
        "review_id": review_id,
        "app_id": app_id,
        "app_name": str(app_meta.get("trackName") or app_meta.get("app_name") or f"App {app_id}"),
        "bundle_id": str(app_meta.get("bundleId") or ""),
        "country": country.lower(),
        "rating": rating,
        "title": _label(entry.get("title")),
        "content": _label(entry.get("content")),
        "author": author,
        "version": _label(entry.get("im:version")),
        "review_time": _label(entry.get("updated")),
        "app_rating": float(app_meta.get("averageUserRating") or 0.0),
        "app_rating_count": int(app_meta.get("userRatingCount") or 0),
        "app_url": str(app_meta.get("trackViewUrl") or f"https://apps.apple.com/{country}/app/id{app_id}"),
    }


async def _search_apps(
    client: httpx.AsyncClient, keyword: str, country: str, limit: int
) -> List[Dict[str, Any]]:
    resp = await client.get(
        _ITUNES_SEARCH_URL,
        params={"term": keyword, "country": country, "entity": "software", "limit": max(1, limit)},
    )
    resp.raise_for_status()
    data = resp.json()
    return [r for r in (data.get("results") or []) if r.get("trackId")]


async def _lookup_apps(
    client: httpx.AsyncClient, app_ids: List[str], country: str
) -> Dict[str, Dict[str, Any]]:
    if not app_ids:
        return {}
    resp = await client.get(
        _ITUNES_LOOKUP_URL,
        params={"id": ",".join(app_ids), "country": country},
    )
    resp.raise_for_status()
    data = resp.json()
    return {
        str(item["trackId"]): item
        for item in (data.get("results") or [])
        if item.get("trackId")
    }


async def _fetch_reviews_page(
    client: httpx.AsyncClient, app_id: str, country: str, page: int, sort_by: str
) -> List[Dict[str, Any]]:
    url = _ITUNES_RSS_URL.format(country=country.lower(), page=page, app_id=app_id, sort_by=sort_by)
    resp = await client.get(url)
    if resp.status_code == 404:
        return []
    resp.raise_for_status()
    feed = (resp.json() or {}).get("feed") or {}
    entries = feed.get("entry")
    if isinstance(entries, dict):
        return [entries]
    if isinstance(entries, list):
        return entries
    return []


async def _collect_for_app(
    client: httpx.AsyncClient,
    app_meta: Dict[str, Any],
    country: str,
    cfg: AppStoreAgentConfig,
    allowed_ratings: Set[int],
    known_ids: Set[str],
    report: AppStoreAgentReport,
) -> None:
    app_id = str(app_meta.get("trackId") or app_meta.get("app_id") or "")
    app_name = str(app_meta.get("trackName") or app_id)
    if not app_id:
        return
    report.apps_processed += 1
    max_pages = min(max(1, cfg.max_pages_per_app), 10)
    sort_by = cfg.sort_by if cfg.sort_by in ("mostrecent", "mosthelpful") else "mostrecent"

    utils.logger.info(f"[appstore.api] 开始拉取 {app_name} (id={app_id}, country={country}) 评论")
    for page in range(1, max_pages + 1):
        if report.reviews_saved >= cfg.max_notes:
            break
        entries = await _fetch_reviews_page(client, app_id, country, page, sort_by)
        parsed = [normalize_rss_entry(e, app_meta, country) for e in entries]
        reviews = [item for item in parsed if item is not None]
        if not reviews:
            break

        for item in reviews:
            if report.reviews_saved >= cfg.max_notes:
                break
            rid = item["review_id"]
            if rid in known_ids:
                report.skipped_existing += 1
                continue
            if item["rating"] not in allowed_ratings:
                report.skipped_filtered += 1
                continue
            combined_text = f"{item['title']} {item['content']}".strip()
            if cfg.min_content_len > 0 and len(combined_text) < cfg.min_content_len:
                report.skipped_filtered += 1
                continue

            await appstore_store.save_appstore_review(item)
            known_ids.add(rid)
            report.reviews_saved += 1
            report.review_ids.append(rid)

        if page < max_pages and report.reviews_saved < cfg.max_notes:
            lo = max(0.0, cfg.min_delay_sec)
            hi = max(lo, cfg.max_delay_sec)
            if hi > 0:
                await asyncio.sleep(random.uniform(lo, hi))


async def run_appstore_agent(cfg: AppStoreAgentConfig) -> AppStoreAgentReport:
    """Execute App Store review collection via official iTunes/RSS APIs."""
    mode = "detail" if cfg.mode == "detail" else "search"
    if mode == "search" and not cfg.keywords:
        return AppStoreAgentReport(status="error", message="搜索模式至少需要提供一个关键词")
    if mode == "detail" and not cfg.specified_ids:
        return AppStoreAgentReport(status="error", message="详情模式至少需要提供一个 App ID 或链接")

    config.SAVE_DATA_OPTION = cfg.save_option
    crawler_type_var.set(mode)

    writer = AsyncFileWriter(platform="appstore", crawler_type=mode)
    known_ids = writer.get_all_existing_raw_ids("contents")
    if known_ids:
        utils.logger.info(f"[appstore.api] 已加载历史去重 ID {len(known_ids)} 条")

    allowed_ratings = parse_rating_set(cfg.rating_filter)
    country = (cfg.country or "us").strip().lower()
    report = AppStoreAgentReport(status="completed")

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(15.0),
        headers={"User-Agent": "MediaCrawler-AppStoreAgent/1.0"},
        follow_redirects=True,
    ) as client:
        if mode == "search":
            for kw in cfg.keywords:
                if report.reviews_saved >= cfg.max_notes:
                    break
                source_keyword_var.set(kw)
                report.keywords_processed += 1
                effective_max_apps = max(
                    cfg.max_apps_per_keyword,
                    min(25, (cfg.max_notes + 49) // 50),
                )
                apps = await _search_apps(client, kw, country, effective_max_apps)
                utils.logger.info(f"[appstore.api] 关键词 '{kw}' 匹配到 {len(apps)} 个 App")
                for app_meta in apps:
                    if report.reviews_saved >= cfg.max_notes:
                        break
                    await _collect_for_app(client, app_meta, country, cfg, allowed_ratings, known_ids, report)
        else:
            targets: List[Tuple[str, str]] = []
            for raw in cfg.specified_ids:
                aid, target_country = extract_app_target(raw, country)
                if aid:
                    targets.append((aid, target_country))
            if not targets:
                return AppStoreAgentReport(status="error", message="未能从输入中解析出有效的 App ID")

            by_country: Dict[str, List[str]] = {}
            for aid, c in targets:
                by_country.setdefault(c, []).append(aid)

            meta_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for c, ids in by_country.items():
                looked = await _lookup_apps(client, ids, c)
                for aid in ids:
                    meta_map[(aid, c)] = looked.get(aid, {"trackId": aid, "trackName": f"App {aid}"})

            for aid, c in targets:
                if report.reviews_saved >= cfg.max_notes:
                    break
                source_keyword_var.set(f"app_{aid}")
                report.keywords_processed += 1
                await _collect_for_app(client, meta_map[(aid, c)], c, cfg, allowed_ratings, known_ids, report)

    report.message = (
        f"采集完成：共检索 {report.apps_processed} 个 App，"
        f"落盘 {report.reviews_saved} 条评论（去重跳过 {report.skipped_existing} 条，"
        f"星级/字数过滤 {report.skipped_filtered} 条）"
    )
    return report
