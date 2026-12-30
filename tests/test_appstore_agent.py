# -*- coding: utf-8 -*-
"""Unit tests for App Store API collector and CrawlerManager wiring."""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from api.schemas import CrawlerStartRequest, CrawlerTypeEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.appstore.api_agent import (
    AppStoreAgentConfig,
    extract_app_target,
    normalize_rss_entry,
    run_appstore_agent,
)


def test_extract_app_target():
    assert extract_app_target("1232780281", "us") == ("1232780281", "us")
    assert extract_app_target("id1232780281", "cn") == ("1232780281", "cn")
    assert extract_app_target(
        "https://apps.apple.com/jp/app/notion-notes-tasks-ai/id1232780281?l=en",
        "us",
    ) == ("1232780281", "jp")


def test_normalize_rss_entry():
    app_meta = {
        "trackId": 1232780281,
        "trackName": "Notion",
        "bundleId": "notion.id",
        "averageUserRating": 4.7,
        "userRatingCount": 5000,
    }
    assert normalize_rss_entry({"id": {"label": "meta-only"}}, app_meta, "us") is None

    parsed = normalize_rss_entry(
        {
            "id": {"label": "999001"},
            "im:rating": {"label": "2"},
            "title": {"label": "Slow sync"},
            "content": {"label": "Mobile app takes forever to open offline notes."},
            "author": {"name": {"label": "alice"}},
            "im:version": {"label": "2.4.1"},
            "updated": {"label": "2026-12-30T10:00:00-07:00"},
        },
        app_meta,
        "US",
    )
    assert parsed is not None
    assert parsed["review_id"] == "999001"
    assert parsed["rating"] == 2
    assert parsed["country"] == "us"
    assert parsed["app_name"] == "Notion"


@pytest.mark.asyncio
async def test_run_appstore_agent_filters_and_dedups(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    async def fake_search(client, keyword, country, limit):
        return [
            {
                "trackId": 1232780281,
                "trackName": "Notion",
                "bundleId": "notion.id",
                "averageUserRating": 4.7,
                "userRatingCount": 1000,
            }
        ]

    async def fake_reviews(client, app_id, country, page, sort_by):
        if page > 1:
            return []
        return [
            {
                "id": {"label": "r1"},
                "im:rating": {"label": "5"},
                "title": {"label": "Love it"},
                "content": {"label": "Works really great for daily notes!"},
                "author": {"name": {"label": "u1"}},
                "im:version": {"label": "1.0"},
                "updated": {"label": "2026-12-30T00:00:00Z"},
            },
            {
                "id": {"label": "r2"},
                "im:rating": {"label": "1"},
                "title": {"label": "Bad"},
                "content": {"label": "No"},
                "author": {"name": {"label": "u2"}},
                "im:version": {"label": "1.0"},
                "updated": {"label": "2026-12-30T00:00:00Z"},
            },
            {
                "id": {"label": "r3"},
                "im:rating": {"label": "2"},
                "title": {"label": "Export broken"},
                "content": {"label": "Batch markdown export keeps failing on large tables."},
                "author": {"name": {"label": "u3"}},
                "im:version": {"label": "1.0"},
                "updated": {"label": "2026-12-30T00:00:00Z"},
            },
        ]

    monkeypatch.setattr("media_platform.appstore.api_agent._search_apps", fake_search)
    monkeypatch.setattr("media_platform.appstore.api_agent._fetch_reviews_page", fake_reviews)

    cfg = AppStoreAgentConfig(
        mode="search",
        keywords=["Notion"],
        country="us",
        rating_filter="1_3",
        min_content_len=10,
        max_notes=10,
        min_delay_sec=0.0,
        max_delay_sec=0.0,
    )
    report1 = await run_appstore_agent(cfg)
    assert report1.status == "completed"
    assert report1.reviews_saved == 1
    assert report1.review_ids == ["r3"]
    assert report1.skipped_filtered == 2  # r1 (5★) and r2 (too short)

    files = list((tmp_path / "data" / "appstore" / "jsonl").glob("search_Notion_contents_*.jsonl"))
    assert len(files) == 1
    saved_obj = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert saved_obj["review_id"] == "r3"
    assert saved_obj["crawl_date"]
    assert saved_obj["crawl_time"]

    # Second run should deduplicate r3
    report2 = await run_appstore_agent(cfg)
    assert report2.reviews_saved == 0
    assert report2.skipped_existing == 1


def test_crawler_manager_builds_appstore_commands(tmp_path):
    mgr = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))

    search_req = CrawlerStartRequest(
        platform=PlatformEnum.APPSTORE,
        crawler_type=CrawlerTypeEnum.SEARCH,
        keywords="Notion",
        appstore_country="cn",
        appstore_rating="1_2",
        appstore_sort="mosthelpful",
        appstore_min_len=25,
        max_notes_count=20,
    )
    cmd_search = mgr._build_command(search_req, "appstore")
    assert "run_appstore_agent.py" in cmd_search
    assert "--mode" in cmd_search and "search" in cmd_search
    assert "--country" in cmd_search and "cn" in cmd_search
    assert "--rating" in cmd_search and "1_2" in cmd_search

    detail_req = CrawlerStartRequest(
        platform=PlatformEnum.APPSTORE,
        crawler_type=CrawlerTypeEnum.DETAIL,
        specified_ids="1232780281",
    )
    cmd_detail = mgr._build_command(detail_req, "appstore")
    assert "--mode" in cmd_detail and "detail" in cmd_detail
    assert "--specified-ids" in cmd_detail and "1232780281" in cmd_detail
