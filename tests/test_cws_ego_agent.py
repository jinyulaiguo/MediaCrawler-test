# -*- coding: utf-8 -*-
"""Unit tests for Chrome Web Store ego-lite collector and CrawlerManager wiring."""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from api.schemas import CrawlerStartRequest, CrawlerTypeEnum, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.cws.ego_agent import (
    CwsEgoAgentConfig,
    extract_extension_id,
    run_cws_ego_agent,
)


def test_extract_extension_id():
    assert extract_extension_id("knheggckgoiihginacbkhaalnibhilkk") == "knheggckgoiihginacbkhaalnibhilkk"
    assert (
        extract_extension_id(
            "https://chromewebstore.google.com/detail/notion-web-clipper/knheggckgoiihginacbkhaalnibhilkk/reviews"
        )
        == "knheggckgoiihginacbkhaalnibhilkk"
    )
    assert extract_extension_id("invalid-id") == ""


@pytest.mark.asyncio
async def test_run_cws_ego_agent_filters_and_dedups(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    async def fake_ego(script: str, timeout_sec: int = 180):
        return {
            "status": "ok",
            "apps": [
                {
                    "extension_id": "knheggckgoiihginacbkhaalnibhilkk",
                    "extension_name": "Notion Web Clipper",
                    "reviews": [
                        {
                            "extension_id": "knheggckgoiihginacbkhaalnibhilkk",
                            "extension_name": "Notion Web Clipper",
                            "rating": 5,
                            "author": "Alice",
                            "review_time": "Dec 14, 2026",
                            "content": "Works great for saving quick pages.",
                            "helpful_count": 0,
                            "ext_rating": 2.9,
                            "extension_url": "https://chromewebstore.google.com/detail/knheggckgoiihginacbkhaalnibhilkk/reviews",
                            "source_key": "notion",
                        },
                        {
                            "extension_id": "knheggckgoiihginacbkhaalnibhilkk",
                            "extension_name": "Notion Web Clipper",
                            "rating": 1,
                            "author": "Bob",
                            "review_time": "Dec 13, 2026",
                            "content": "Broken",
                            "helpful_count": 0,
                            "ext_rating": 2.9,
                            "extension_url": "https://chromewebstore.google.com/detail/knheggckgoiihginacbkhaalnibhilkk/reviews",
                            "source_key": "notion",
                        },
                        {
                            "extension_id": "knheggckgoiihginacbkhaalnibhilkk",
                            "extension_name": "Notion Web Clipper",
                            "rating": 2,
                            "author": "Carol",
                            "review_time": "Aug 4, 2026",
                            "content": "Clipper fails to capture code blocks and tables cleanly.",
                            "helpful_count": 3,
                            "ext_rating": 2.9,
                            "extension_url": "https://chromewebstore.google.com/detail/knheggckgoiihginacbkhaalnibhilkk/reviews",
                            "source_key": "notion",
                        },
                    ],
                }
            ],
        }

    monkeypatch.setattr("media_platform.cws.ego_agent._run_ego_nodejs", fake_ego)

    cfg = CwsEgoAgentConfig(
        mode="search",
        keywords=["notion"],
        rating_filter="1_3",
        min_content_len=10,
        max_notes=10,
    )
    report1 = await run_cws_ego_agent(cfg)
    assert report1.status == "completed"
    assert report1.reviews_saved == 1
    assert report1.skipped_filtered == 2  # 5-star and too short

    files = list((tmp_path / "data" / "cws" / "jsonl").glob("search_notion_contents_*.jsonl"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert saved["rating"] == 2
    assert saved["helpful_count"] == 3
    assert saved["crawl_date"]
    assert saved["crawl_time"]

    # Second run should deduplicate by generated review_id
    report2 = await run_cws_ego_agent(cfg)
    assert report2.reviews_saved == 0
    assert report2.skipped_existing == 1


def test_crawler_manager_builds_cws_commands(tmp_path):
    mgr = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))

    search_req = CrawlerStartRequest(
        platform=PlatformEnum.CWS,
        engine=EngineEnum.EGO_LITE,
        crawler_type=CrawlerTypeEnum.SEARCH,
        keywords="notion",
        cws_lang="zh-CN",
        cws_rating="1_2",
        cws_sort="mosthelpful",
        cws_min_len=25,
        max_notes_count=15,
    )
    cmd_search = mgr._build_command(search_req, "cws")
    assert "run_cws_ego_agent.py" in cmd_search
    assert "--mode" in cmd_search and "search" in cmd_search
    assert "--lang" in cmd_search and "zh-CN" in cmd_search
    assert "--rating" in cmd_search and "1_2" in cmd_search

    detail_req = CrawlerStartRequest(
        platform=PlatformEnum.CWS,
        engine=EngineEnum.EGO_LITE,
        crawler_type=CrawlerTypeEnum.DETAIL,
        specified_ids="knheggckgoiihginacbkhaalnibhilkk",
    )
    cmd_detail = mgr._build_command(detail_req, "cws")
    assert "--mode" in cmd_detail and "detail" in cmd_detail
    assert "--specified-ids" in cmd_detail and "knheggckgoiihginacbkhaalnibhilkk" in cmd_detail
