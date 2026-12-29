# -*- coding: utf-8 -*-
"""Tests for Douyin stateless ingest and ego-lite deterministic agent."""

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from media_platform.douyin import ego_agent
from media_platform.douyin.ego_agent import DouyinEgoAgentConfig, run_douyin_ego_agent
from media_platform.douyin.ingest import ingest_douyin_payload


def _read_jsonl(tmp_path: Path, pattern: str) -> list[dict]:
    files = list(tmp_path.rglob(pattern))
    assert files, f"Expected file matching {pattern}"
    rows = []
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


@pytest.mark.asyncio
async def test_douyin_ingest_search_detail_comment_and_risk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)

    search_payload = {
        "status_code": 0,
        "data": [
            {
                "aweme_info": {
                    "aweme_id": "71001",
                    "aweme_type": 0,
                    "desc": "AI工作流实操",
                    "create_time": 1700000000,
                    "author": {"uid": "u1", "nickname": "抖音作者"},
                    "statistics": {"digg_count": 100, "collect_count": 20, "comment_count": 5, "share_count": 2},
                }
            }
        ],
    }
    res1 = await ingest_douyin_payload(search_payload, source_keyword="AI工作流", save_option="jsonl")
    assert res1.status == "ok" and res1.awemes_saved == 1

    comment_payload = {
        "status_code": 0,
        "comments": [
            {
                "cid": "c9001",
                "aweme_id": "71001",
                "text": "这个工具太实用了",
                "create_time": 1700000100,
                "digg_count": 3,
                "reply_id": "0",
                "user": {"uid": "u2", "nickname": "评论用户"},
            }
        ],
    }
    res2 = await ingest_douyin_payload(comment_payload, aweme_id="71001", source_keyword="AI工作流", save_option="jsonl")
    assert res2.status == "ok" and res2.comments_saved == 1

    risk_res = await ingest_douyin_payload("<div>请完成滑动验证后继续</div>", source_keyword="AI工作流")
    assert risk_res.risk_detected is True and risk_res.status == "risk_blocked"

    contents = _read_jsonl(tmp_path, "search_AI工作流_contents_*.jsonl")
    comments = _read_jsonl(tmp_path, "search_AI工作流_comments_*.jsonl")
    assert len(contents) == 1 and contents[0]["aweme_id"] == "71001"
    assert len(comments) == 1 and comments[0]["comment_id"] == "c9001"


@pytest.mark.asyncio
async def test_douyin_ego_agent_flow_and_skip_existing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ego_agent.asyncio, "sleep", AsyncMock())

    rounds = [
        {
            "loginRequired": False,
            "hitRisk": None,
            "cards": [{"aweme_id": "71002", "href": "/video/71002"}],
            "captured": [],
        },
        {
            "found": True,
            "awemeId": "71002",
            "loginRequired": False,
            "hitRisk": None,
            "captured": [
                {
                    "url": "https://www.douyin.com/aweme/v1/web/aweme/detail/",
                    "data": {
                        "status_code": 0,
                        "aweme_detail": {
                            "aweme_id": "71002",
                            "aweme_type": 0,
                            "desc": "视频详情",
                            "create_time": 1700000200,
                            "author": {"uid": "u3", "nickname": "作者3"},
                            "statistics": {"digg_count": 50},
                        },
                    },
                }
            ],
            "html": None,
        },
        {"finished": True},
    ]
    monkeypatch.setattr(ego_agent, "_run_ego_nodejs", AsyncMock(side_effect=rounds))

    report = await run_douyin_ego_agent(
        DouyinEgoAgentConfig(keywords=["AI工作流"], max_notes=1, min_delay_sec=0, max_delay_sec=0, save_option="jsonl")
    )
    assert report.status == "completed"
    assert report.awemes_visited == 1
    assert report.awemes_saved == 1


def test_douyin_filter_targets_and_command_args(tmp_path: Path):
    from api.schemas import CrawlerStartRequest, EngineEnum, PlatformEnum
    from api.services.crawler_manager import CrawlerManager
    from api.services.task_store import TaskStore

    targets = ego_agent._resolve_dy_filter_targets(
        DouyinEgoAgentConfig(
            keywords=["AI工作流"],
            sort_type="2",
            publish_time="7",
            duration="1_5m",
            search_scope="following",
            content_type="video",
        )
    )
    assert targets == [
        {"group": "排序依据", "label": "最新发布"},
        {"group": "发布时间", "label": "一周内"},
        {"group": "视频时长", "label": "1-5分钟"},
        {"group": "搜索范围", "label": "关注的人"},
        {"group": "内容形式", "label": "视频"},
    ]

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.DOUYIN],
        engine=EngineEnum.EGO_LITE,
        keywords="AI工作流",
        dy_sort_type="2",
        dy_publish_time="7",
        dy_duration="1_5m",
        dy_search_scope="following",
        dy_content_type="video",
    )
    cmd = manager._build_command(req, "dy")
    assert "run_dy_ego_agent.py" in cmd
    assert "--sort-type" in cmd and "2" in cmd
    assert "--publish-time" in cmd and "7" in cmd
    assert "--duration" in cmd and "1_5m" in cmd
    assert "--search-scope" in cmd and "following" in cmd
    assert "--content-type" in cmd and "video" in cmd
