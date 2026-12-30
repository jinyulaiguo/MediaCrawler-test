# -*- coding: utf-8 -*-
"""Unit tests for Reddit ego-lite MVP schema, noise filtering, URL builder, and routing."""

import asyncio
import json

from api.schemas import CrawlerStartRequest, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.reddit.ego_agent import RedditEgoAgentConfig, build_reddit_search_url
from media_platform.reddit.ingest import ingest_reddit_payload


def test_ingest_reddit_mvp_fields_and_noise_filtering(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl", raising=False)
    monkeypatch.chdir(tmp_path)

    payload = {
        "httpStatus": 200,
        "data": [
            {
                "data": {
                    "children": [
                        {
                            "kind": "t3",
                            "data": {
                                "id": "1ysr354",
                                "subreddit": "SaaS",
                                "link_flair_text": "Need Advice",
                                "title": "Looking for workflow tool",
                                "selftext": "Current tools are too clunky.",
                                "is_self": True,
                                "author": "founder_1",
                                "score": 120,
                                "upvote_ratio": 0.95,
                                "num_comments": 25,
                                "created_utc": 1798134061,
                                "permalink": "/r/SaaS/comments/1ysr354/looking_for_workflow_tool/",
                            },
                        }
                    ]
                }
            },
            {
                "data": {
                    "children": [
                        {
                            "kind": "t1",
                            "data": {
                                "id": "bot1",
                                "author": "AutoModerator",
                                "body": "Read the rules",
                                "score": 1,
                            },
                        },
                        {
                            "kind": "t1",
                            "data": {
                                "id": "del1",
                                "author": "someone",
                                "body": "[deleted]",
                                "score": 5,
                            },
                        },
                        {
                            "kind": "t1",
                            "data": {
                                "id": "c1",
                                "author": "Alice",
                                "is_submitter": False,
                                "body": "Try tool X as workaround",
                                "score": 45,
                                "created_utc": 1798134100,
                                "replies": {
                                    "data": {
                                        "children": [
                                            {
                                                "kind": "t1",
                                                "data": {
                                                    "id": "c2_low",
                                                    "author": "LowUser",
                                                    "body": "meh",
                                                    "score": 1,
                                                },
                                            },
                                            {
                                                "kind": "t1",
                                                "data": {
                                                    "id": "c2_hi",
                                                    "author": "founder_1",
                                                    "is_submitter": True,
                                                    "body": "Yes, willing to pay $20/mo for it",
                                                    "score": 12,
                                                    "created_utc": 1798134200,
                                                    "replies": {
                                                        "data": {
                                                            "children": [
                                                                {
                                                                    "kind": "t1",
                                                                    "data": {
                                                                        "id": "c3_deep",
                                                                        "author": "DeepUser",
                                                                        "body": "off-topic",
                                                                        "score": 99,
                                                                    },
                                                                }
                                                            ]
                                                        }
                                                    },
                                                },
                                            },
                                        ]
                                    }
                                },
                            },
                        },
                    ]
                }
            },
        ],
    }

    res = asyncio.run(
        ingest_reddit_payload(
            payload,
            source_keyword="workflow",
            save_option="jsonl",
            enable_comments=True,
            enable_sub_comments=True,
        )
    )
    assert res.status == "ok"
    assert res.posts_saved == 1
    assert res.comments_saved == 2  # only c1 (depth 0) + c2_hi (depth 1, score>=2)

    contents_files = list((tmp_path / "data" / "reddit" / "jsonl").glob("search_workflow_contents_*.jsonl"))
    comments_files = list((tmp_path / "data" / "reddit" / "jsonl").glob("search_workflow_comments_*.jsonl"))
    post_rec = json.loads(contents_files[0].read_text(encoding="utf-8").strip())
    assert post_rec["link_flair_text"] == "Need Advice"
    assert "author" not in post_rec

    comment_lines = [json.loads(line) for line in comments_files[0].read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(comment_lines) == 2
    assert comment_lines[0]["comment_id"] == "c1"
    assert comment_lines[0]["depth"] == 0
    assert comment_lines[1]["comment_id"] == "c2_hi"
    assert comment_lines[1]["depth"] == 1
    assert comment_lines[1]["is_submitter"] is True


def test_drop_low_discussion_link_post(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl", raising=False)
    monkeypatch.chdir(tmp_path)

    payload = {
        "httpStatus": 200,
        "data": [
            {
                "data": {
                    "children": [
                        {
                            "kind": "t3",
                            "data": {
                                "id": "linkonly",
                                "subreddit": "pics",
                                "title": "Check this meme",
                                "selftext": "",
                                "is_self": False,
                                "num_comments": 1,
                            },
                        }
                    ]
                }
            }
        ],
    }
    res = asyncio.run(ingest_reddit_payload(payload, source_keyword="meme", save_option="jsonl"))
    assert res.status == "filtered"
    assert res.posts_saved == 0


def test_ingest_reddit_risk_detection():
    res = asyncio.run(ingest_reddit_payload({"httpStatus": 429}, persist=False))
    assert res.status == "risk_blocked"
    assert res.risk_detected is True


def test_reddit_search_url_and_manager_command(tmp_path):
    cfg = RedditEgoAgentConfig(
        keywords=["AI"],
        sort="top",
        time_range="week",
        subreddit="r/ArtificialInteligence",
    )
    url = build_reddit_search_url("AI", cfg)
    assert "/r/ArtificialInteligence/search/" in url
    assert "sort=top" in url
    assert "t=week" in url
    assert "restrict_sr=1" in url

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.REDDIT],
        engine=EngineEnum.EGO_LITE,
        keywords="AI",
        max_notes_count=5,
        enable_comments=True,
        enable_sub_comments=True,
        reddit_sort="top",
        reddit_time_range="week",
        reddit_subreddit="ArtificialInteligence",
    )
    cmd = manager._build_command(req, PlatformEnum.REDDIT.value)
    assert "run_reddit_ego_agent.py" in cmd
    assert "--enable-sub-comments" in cmd
    assert "--sort" in cmd and "top" in cmd
    assert "--time-range" in cmd and "week" in cmd
    assert "--subreddit" in cmd and "ArtificialInteligence" in cmd
