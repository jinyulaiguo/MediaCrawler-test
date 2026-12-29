# -*- coding: utf-8 -*-
"""Unit tests for X (Twitter) ego-lite ingest, search URL builder, and manager routing."""

import asyncio
import json

from api.schemas import CrawlerStartRequest, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.x.ego_agent import XEgoAgentConfig, build_x_search_url
from media_platform.x.ingest import ingest_x_payload


def test_ingest_x_tweet_and_replies_persist(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl", raising=False)
    monkeypatch.chdir(tmp_path)

    payload = {
        "loginRequired": False,
        "hitRisk": None,
        "tweet": {
            "tweet_id": "2133743338071212488",
            "author_name": "Elon Musk",
            "author_handle": "@elonmusk",
            "text": "Grok 1.7T is in RL.",
            "publish_time": "9:57 AM · Dec 18, 2026",
            "reply_count": 3137,
            "repost_count": 4743,
            "like_count": 40805,
            "images": ["https://pbs.twimg.com/media/abc.jpg"],
            "tweet_url": "https://x.com/elonmusk/status/2133743338071212488",
        },
        "replies": [
            {
                "tweet_id": "2133751013802668205",
                "author_name": "cho.sh",
                "author_handle": "@anaclumos",
                "text": "Looking forward!",
                "publish_time": "Dec 18",
                "reply_count": 10,
                "repost_count": 2,
                "like_count": 50,
                "tweet_url": "https://x.com/anaclumos/status/2133751013802668205",
            }
        ],
    }

    res = asyncio.run(ingest_x_payload(payload, source_keyword="AI", save_option="jsonl", enable_comments=True))
    assert res.status == "ok"
    assert res.tweets_saved == 1
    assert res.replies_saved == 1
    assert res.tweet_ids == ["2133743338071212488"]

    contents_files = list((tmp_path / "data" / "x" / "jsonl").glob("search_AI_contents_*.jsonl"))
    comments_files = list((tmp_path / "data" / "x" / "jsonl").glob("search_AI_comments_*.jsonl"))
    assert len(contents_files) == 1
    assert len(comments_files) == 1

    tweet_rec = json.loads(contents_files[0].read_text(encoding="utf-8").strip())
    reply_rec = json.loads(comments_files[0].read_text(encoding="utf-8").strip())
    assert tweet_rec["tweet_id"] == "2133743338071212488"
    assert tweet_rec["like_count"] == 40805
    assert reply_rec["comment_id"] == "2133751013802668205"
    assert reply_rec["tweet_id"] == "2133743338071212488"


def test_ingest_x_risk_and_login_detection():
    res = asyncio.run(ingest_x_payload({"loginRequired": True}, persist=False))
    assert res.status == "login_required"
    assert res.risk_detected is True

    r2 = asyncio.run(ingest_x_payload({"hitRisk": "Rate limit exceeded"}, persist=False))
    assert r2.status == "risk_blocked"
    assert r2.risk_detected is True


def test_x_search_url_and_manager_command(tmp_path):
    cfg = XEgoAgentConfig(
        keywords=["AI"],
        sort_tab="live",
        lang="en",
        min_faves=100,
        min_retweets=20,
        since="2026-12-01",
        until="2026-12-30",
    )
    url = build_x_search_url("AI", cfg)
    assert "f=live" in url
    assert "lang%3Aen" in url
    assert "min_faves%3A100" in url
    assert "min_retweets%3A20" in url
    assert "since%3A2026-12-01" in url
    assert "until%3A2026-12-30" in url

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.X],
        engine=EngineEnum.EGO_LITE,
        keywords="AI",
        max_notes_count=5,
        enable_comments=True,
        x_sort_tab="live",
        x_lang="zh",
        x_min_faves=50,
    )
    cmd = manager._build_command(req, PlatformEnum.X.value)
    assert "run_x_ego_agent.py" in cmd
    assert "--sort-tab" in cmd and "live" in cmd
    assert "--lang" in cmd and "zh" in cmd
    assert "--min-faves" in cmd and "50" in cmd
    assert "--no-comments" not in cmd
