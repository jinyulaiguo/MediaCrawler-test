# -*- coding: utf-8 -*-
"""Tests for SQLite task store and multi-platform parallel / per-platform queue manager."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from api.schemas import CrawlerStartRequest, CrawlerTypeEnum, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.xhs.client import XiaoHongShuClient
from media_platform.xhs.ego_agent import XhsEgoAgentConfig, _resolve_filter_targets


def _make_fake_process(returncode: int = 0) -> MagicMock:
    proc = MagicMock()
    state = {"code": None}
    proc.poll.side_effect = lambda: state["code"]

    def _terminate(*_args, **_kwargs):
        state["code"] = returncode

    proc.send_signal.side_effect = _terminate
    proc.kill.side_effect = _terminate
    proc.returncode = returncode
    proc.stdout = None
    return proc


def test_task_store_restart_marks_active_tasks_stopped(tmp_path: Path):
    db_file = tmp_path / "tasks.db"
    store = TaskStore(db_path=db_file)

    t1 = store.create_task(
        platform="xhs",
        engine="native",
        crawler_type="search",
        keywords="AI",
        config={"platform": "xhs"},
        status="running",
    )
    t2 = store.create_task(
        platform="dy",
        engine="native",
        crawler_type="search",
        keywords="AI",
        config={"platform": "dy"},
        status="queued",
    )
    t3 = store.create_task(
        platform="bili",
        engine="native",
        crawler_type="search",
        keywords="AI",
        config={"platform": "bili"},
        status="completed",
    )

    # Simulate service restart
    restarted_store = TaskStore(db_path=db_file)
    r1 = restarted_store.get_task(t1["id"])
    r2 = restarted_store.get_task(t2["id"])
    r3 = restarted_store.get_task(t3["id"])

    assert r1 is not None and r1["status"] == "stopped"
    assert r2 is not None and r2["status"] == "stopped"
    assert r3 is not None and r3["status"] == "completed"


def test_multi_platform_parallel_and_same_platform_queue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    async def _run():
        store = TaskStore(db_path=tmp_path / "tasks.db")
        manager = CrawlerManager(task_store=store)

        spawned: list[list[str]] = []
        procs: list[MagicMock] = []

        def fake_spawn(cmd: list[str]):
            spawned.append(cmd)
            proc = _make_fake_process()
            procs.append(proc)
            return proc

        async def noop_reader(task_id: str, platform: str):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                pass

        monkeypatch.setattr(manager, "_spawn_subprocess", fake_spawn)
        monkeypatch.setattr(manager, "_read_output", noop_reader)

        # Submit 1 multi-platform request across xhs + dy -> both start immediately in parallel
        req1 = CrawlerStartRequest(
            platforms=[PlatformEnum.XHS, PlatformEnum.DOUYIN],
            crawler_type=CrawlerTypeEnum.SEARCH,
            keywords="AI工作流",
        )
        batch1 = await manager.submit_tasks(req1)
        assert len(batch1) == 2
        assert {t["platform"] for t in batch1} == {"xhs", "dy"}
        assert all(t["status"] == "running" for t in batch1)

        status = manager.get_status()
        assert status["status"] == "running"
        assert status["running_count"] == 2
        assert set(status["running_platforms"]) == {"xhs", "dy"}

        # Submit another xhs task -> must be queued on xhs while dy/xhs keep running
        req2 = CrawlerStartRequest(
            platforms=[PlatformEnum.XHS],
            crawler_type=CrawlerTypeEnum.SEARCH,
            keywords="MCP",
        )
        batch2 = await manager.submit_tasks(req2)
        assert len(batch2) == 1
        queued_xhs = batch2[0]
        assert queued_xhs["status"] == "queued"
        assert manager.get_status()["queued_count"] == 1

        # Stop the first xhs task -> queued xhs task should automatically start
        first_xhs_id = next(t["id"] for t in batch1 if t["platform"] == "xhs")
        stopped = await manager.stop(task_id=first_xhs_id)
        assert stopped is True

        updated_second_xhs = store.get_task(queued_xhs["id"])
        assert updated_second_xhs is not None
        assert updated_second_xhs["status"] == "running"

        # Cleanup all active tasks
        assert await manager.stop() is True

    asyncio.run(_run())


def test_ego_lite_command_and_unsupported_platform_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    async def _run():
        store = TaskStore(db_path=tmp_path / "tasks.db")
        manager = CrawlerManager(task_store=store)
        spawned: list[list[str]] = []

        def fake_spawn(cmd: list[str]):
            spawned.append(cmd)
            return _make_fake_process()

        async def noop_reader(task_id: str, platform: str):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                pass

        monkeypatch.setattr(manager, "_spawn_subprocess", fake_spawn)
        monkeypatch.setattr(manager, "_read_output", noop_reader)

        req = CrawlerStartRequest(
            platforms=[PlatformEnum.XHS, PlatformEnum.DOUYIN, PlatformEnum.KUAISHOU],
            engine=EngineEnum.EGO_LITE,
            keywords="Agent",
        )
        tasks = await manager.submit_tasks(req)
        by_plat = {t["platform"]: t for t in tasks}

        assert by_plat["xhs"]["status"] == "running"
        assert by_plat["dy"]["status"] == "running"
        assert "run_xhs_ego_agent.py" in spawned[0]
        assert "run_dy_ego_agent.py" in spawned[1]
        assert by_plat["ks"]["status"] == "failed"
        assert "排期" in (by_plat["ks"]["error_message"] or "")

        await manager.stop()

    asyncio.run(_run())


def test_xhs_search_filters_mapping_and_command_args(tmp_path: Path):
    filters = XiaoHongShuClient.build_search_filters(
        sort_type="time_descending",
        note_type="image",
        publish_time="week",
        search_scope="following",
        location="same_city",
    )
    assert filters == [
        {"tags": ["time_descending"], "type": "sort_type"},
        {"tags": ["图文"], "type": "filter_note_type"},
        {"tags": ["一周内"], "type": "filter_note_time"},
        {"tags": ["已关注"], "type": "filter_note_range"},
        {"tags": ["同城"], "type": "filter_pos_distance"},
    ]

    dom_targets = _resolve_filter_targets(
        XhsEgoAgentConfig(
            keywords=["AI工作流"],
            sort_type="comment_descending",
            note_type="video",
            publish_time="day",
            search_scope="unviewed",
            location="nearby",
        )
    )
    assert dom_targets == [
        {"group": "排序依据", "label": "最多评论"},
        {"group": "笔记类型", "label": "视频"},
        {"group": "发布时间", "label": "一天内"},
        {"group": "搜索范围", "label": "未看过"},
        {"group": "位置距离", "label": "附近"},
    ]

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.XHS],
        engine=EngineEnum.EGO_LITE,
        keywords="AI工作流",
        xhs_sort_type="time_descending",
        xhs_note_type="image",
        xhs_publish_time="week",
        xhs_search_scope="following",
        xhs_location="same_city",
    )
    ego_cmd = manager._build_command(req, "xhs")
    assert "--publish-time" in ego_cmd and "week" in ego_cmd
    assert "--note-type" in ego_cmd and "image" in ego_cmd

    native_req = req.model_copy(update={"engine": EngineEnum.NATIVE})
    native_cmd = manager._build_command(native_req, "xhs")
    assert "--xhs_publish_time" in native_cmd and "week" in native_cmd
    assert "--sort_type" in native_cmd and "time_descending" in native_cmd


def test_api_rejects_multi_platform_submission():
    from fastapi import HTTPException
    from api.routers.crawler import start_crawler

    req = CrawlerStartRequest(
        platforms=[PlatformEnum.XHS, PlatformEnum.DOUYIN],
        keywords="AI工作流",
    )
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(start_crawler(req))
    assert exc_info.value.status_code == 400

