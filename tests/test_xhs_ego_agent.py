# -*- coding: utf-8 -*-
"""内置 ego-lite 小红书采集 Agent 单元测试。"""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from media_platform.xhs import ego_agent
from media_platform.xhs.ego_agent import XhsEgoAgentConfig, run_xhs_ego_agent


def _read_jsonl(base_dir: Path, pattern: str) -> list[dict]:
    records = []
    for path in (base_dir / "data").rglob(pattern):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    return records


@pytest.mark.asyncio
async def test_ego_agent_full_flow_with_random_delay_and_max_notes(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    sleep_calls: list[float] = []

    async def fake_sleep(sec: float):
        sleep_calls.append(sec)

    monkeypatch.setattr(ego_agent.asyncio, "sleep", fake_sleep)

    rounds = [
        # Round 1: search page with 3 cards + search_json
        {
            "loginRequired": False,
            "hitRisk": None,
            "cards": [
                {"note_id": "n1", "href": "/explore/n1?xsec_token=tok_from_card", "xsec_token": "tok_from_card"},
                {"note_id": "n2", "href": "/explore/n2", "xsec_token": ""},
                {"note_id": "n3", "href": "/explore/n3", "xsec_token": ""},
            ],
            "captured": [
                {
                    "url": "https://edith.xiaohongshu.com/api/sns/web/v1/search/notes",
                    "data": {
                        "code": 0,
                        "success": True,
                        "data": {
                            "items": [
                                {
                                    "id": "n1",
                                    "model_type": "note",
                                    "xsec_token": "tok1",
                                    "note_card": {
                                        "display_title": "搜索卡片1",
                                        "user": {"user_id": "u1", "nickname": "作者1"},
                                        "interact_info": {"liked_count": "10"},
                                    },
                                }
                            ]
                        },
                    },
                }
            ],
        },
        # Round 2: detail n1 (feed + comment)
        {
            "found": True,
            "noteId": "n1",
            "loginRequired": False,
            "hitRisk": None,
            "captured": [
                {
                    "url": "https://edith.xiaohongshu.com/api/sns/web/v1/feed",
                    "data": {
                        "code": 0,
                        "success": True,
                        "data": {
                            "items": [
                                {
                                    "id": "n1",
                                    "note_card": {
                                        "note_id": "n1",
                                        "title": "详情标题1",
                                        "desc": "详情正文1",
                                        "user": {"user_id": "u1", "nickname": "作者1"},
                                        "interact_info": {"liked_count": "20"},
                                    },
                                }
                            ]
                        },
                    },
                },
                {
                    "url": "https://edith.xiaohongshu.com/api/sns/web/v2/comment/page",
                    "data": {
                        "code": 0,
                        "success": True,
                        "data": {
                            "comments": [
                                {
                                    "id": "c1",
                                    "content": "评论内容1",
                                    "create_time": 1700000000,
                                    "user_info": {"user_id": "cu1", "nickname": "用户A"},
                                }
                            ]
                        },
                    },
                },
            ],
            "html": None,
        },
        # Round 3: detail n2 (fallback HTML)
        {
            "found": True,
            "noteId": "n2",
            "loginRequired": False,
            "hitRisk": None,
            "captured": [],
            "html": (
                '<html><script>window.__INITIAL_STATE__={"note":{"noteDetailMap":{"n2":{"note":{'
                '"noteId":"n2","title":"HTML标题2","desc":"正文2","user":{"userId":"u2","nickname":"作者2"},'
                '"interactInfo":{"likedCount":"5"}}}}}}</script></html>'
            ),
        },
        # Round 4: finish TaskSpace
        {"finished": True},
    ]

    mock_runner = AsyncMock(side_effect=rounds)
    monkeypatch.setattr(ego_agent, "_run_ego_nodejs", mock_runner)

    cfg = XhsEgoAgentConfig(
        keywords=["AI工具"],
        max_notes=2,
        min_delay_sec=3.0,
        max_delay_sec=8.0,
        save_option="jsonl",
    )
    report = await run_xhs_ego_agent(cfg)

    assert report.status == "completed"
    assert report.notes_visited == 2
    assert report.notes_saved == 3  # 1 search card + 2 details
    assert report.comments_saved == 1
    assert set(report.note_ids) == {"n1", "n2"}
    assert len(sleep_calls) == 2
    assert all(3.0 <= d <= 8.0 for d in sleep_calls)
    assert mock_runner.await_count == 4

    saved_notes = _read_jsonl(tmp_path, "search_AI工具_contents_*.jsonl")
    assert len(saved_notes) == 2
    detail_n1 = next(n for n in saved_notes if n["note_id"] == "n1")
    assert detail_n1["title"] == "详情标题1"
    assert detail_n1["xsec_token"] == "tok_from_card"
    saved_comments = _read_jsonl(tmp_path, "search_AI工具_comments_*.jsonl")
    assert len(saved_comments) == 1
    assert saved_comments[0]["content"] == "评论内容1"


@pytest.mark.asyncio
async def test_ego_agent_stops_on_login_required(monkeypatch):
    mock_runner = AsyncMock(
        return_value={
            "loginRequired": True,
            "hitRisk": None,
            "cards": [],
            "captured": [],
        }
    )
    monkeypatch.setattr(ego_agent, "_run_ego_nodejs", mock_runner)

    report = await run_xhs_ego_agent(XhsEgoAgentConfig(keywords=["测试"]))

    assert report.status == "login_required"
    assert report.notes_visited == 0
    # 仅执行了搜索轮，未触发 finish 销毁现场
    assert mock_runner.await_count == 1


@pytest.mark.asyncio
async def test_ego_agent_aborts_immediately_on_risk_block(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ego_agent.asyncio, "sleep", AsyncMock())

    mock_runner = AsyncMock(
        side_effect=[
            {
                "loginRequired": False,
                "hitRisk": None,
                "cards": [
                    {"note_id": "n1", "href": "/explore/n1"},
                    {"note_id": "n2", "href": "/explore/n2"},
                ],
                "captured": [],
            },
            {
                "found": True,
                "noteId": "n1",
                "loginRequired": False,
                "hitRisk": None,
                "captured": [
                    {
                        "url": "https://edith.xiaohongshu.com/api/sns/web/v1/feed",
                        "data": {"code": 300011, "success": False, "msg": "账号异常"},
                    }
                ],
                "html": None,
            },
        ]
    )
    monkeypatch.setattr(ego_agent, "_run_ego_nodejs", mock_runner)

    report = await run_xhs_ego_agent(XhsEgoAgentConfig(keywords=["测试"], max_notes=5))

    assert report.status == "risk_blocked"
    assert report.risk_detected is True
    assert report.risk_code == "300011"
    # 触发风控后立即中止，不会去点第 2 条 n2，也不会销毁现场
    assert report.notes_visited == 1
    assert mock_runner.await_count == 2
