# -*- coding: utf-8 -*-
"""Unit tests for G2 ego-lite collector and CrawlerManager wiring."""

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
from media_platform.g2.ego_agent import (
    G2EgoAgentConfig,
    extract_product_slug,
    run_g2_ego_agent,
)


def test_extract_product_slug():
    assert extract_product_slug("Notion") == "notion"
    assert extract_product_slug("Monday.com") == "monday-com"
    assert (
        extract_product_slug("https://www.g2.com/products/notion/reviews?order=most_recent")
        == "notion"
    )
    assert extract_product_slug("   ") == ""


@pytest.mark.asyncio
async def test_run_g2_ego_agent_filters_dedups_and_risk_stop(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    async def fake_ego(script: str, timeout_sec: int = 180):
        return {
            "status": "ok",
            "products": [
                {
                    "slug": "notion",
                    "product_name": "Notion",
                    "reviews": [
                        {
                            "review_id": "g2_101",
                            "product_slug": "notion",
                            "product_name": "Notion",
                            "rating": 5,
                            "title": "Amazing",
                            "pros": "Very flexible.",
                            "cons": "No major complaints so far.",
                            "problems_solved": "Notes",
                            "author": "Alice",
                            "author_role": "PM",
                            "company_size": "Small-Business",
                            "review_time": "12/29/2026",
                            "review_url": "https://www.g2.com/products/notion/reviews#notion-review-101",
                            "source_key": "Notion",
                        },
                        {
                            "review_id": "g2_102",
                            "product_slug": "notion",
                            "product_name": "Notion",
                            "rating": 2,
                            "title": "Pricing confusion",
                            "pros": "Customizable templates",
                            "cons": "Unclear plan limits and slow mobile search.",
                            "problems_solved": "Team wiki",
                            "author": "Daniel S.",
                            "author_role": "Operations manager",
                            "company_size": "Small-Business (50 or fewer emp.)",
                            "review_time": "12/29/2026",
                            "review_url": "https://www.g2.com/products/notion/reviews#notion-review-102",
                            "source_key": "Notion",
                        },
                    ],
                }
            ],
        }

    monkeypatch.setattr("media_platform.g2.ego_agent._run_ego_nodejs", fake_ego)

    cfg = G2EgoAgentConfig(
        mode="search",
        keywords=["Notion"],
        rating_filter="1_3",
        min_content_len=10,
        max_notes=10,
    )
    report1 = await run_g2_ego_agent(cfg)
    assert report1.status == "completed"
    assert report1.reviews_saved == 1
    assert report1.review_ids == ["g2_102"]
    assert report1.skipped_filtered == 1

    files = list((tmp_path / "data" / "g2" / "jsonl").glob("search_Notion_contents_*.jsonl"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert saved["cons"] == "Unclear plan limits and slow mobile search."
    assert saved["crawl_date"]

    # Second run deduplicates g2_102
    report2 = await run_g2_ego_agent(cfg)
    assert report2.reviews_saved == 0
    assert report2.skipped_existing == 1

    # Risk block reporting
    async def fake_risk(script: str, timeout_sec: int = 180):
        return {"status": "risk_blocked", "products": []}

    monkeypatch.setattr("media_platform.g2.ego_agent._run_ego_nodejs", fake_risk)
    report_risk = await run_g2_ego_agent(cfg)
    assert report_risk.status == "risk_blocked"
    assert report_risk.risk_detected is True


def test_crawler_manager_builds_g2_commands(tmp_path):
    mgr = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))

    search_req = CrawlerStartRequest(
        platform=PlatformEnum.G2,
        engine=EngineEnum.EGO_LITE,
        crawler_type=CrawlerTypeEnum.SEARCH,
        keywords="Notion",
        g2_rating="1_2",
        g2_sort="most_helpful",
        g2_min_len=25,
        max_notes_count=15,
        min_delay_sec=6.0,
        max_delay_sec=12.0,
    )
    cmd_search = mgr._build_command(search_req, "g2")
    assert "run_g2_ego_agent.py" in cmd_search
    assert "--mode" in cmd_search and "search" in cmd_search
    assert "--rating" in cmd_search and "1_2" in cmd_search
    assert "--min-delay" in cmd_search and "6.0" in cmd_search
    assert "--max-delay" in cmd_search and "12.0" in cmd_search

    detail_req = CrawlerStartRequest(
        platform=PlatformEnum.G2,
        engine=EngineEnum.EGO_LITE,
        crawler_type=CrawlerTypeEnum.DETAIL,
        specified_ids="https://www.g2.com/products/notion/reviews",
    )
    cmd_detail = mgr._build_command(detail_req, "g2")
    assert "--mode" in cmd_detail and "detail" in cmd_detail
    assert "--specified-ids" in cmd_detail
