# -*- coding: utf-8 -*-
"""Unit tests for Boss Zhipin ego-lite ingest, URL filters, and manager routing."""

import asyncio
import json

from api.schemas import CrawlerStartRequest, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.boss.ego_agent import BossEgoAgentConfig, build_boss_search_url
from media_platform.boss.ingest import ingest_boss_payload


def test_ingest_boss_detail_and_persist(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl", raising=False)
    monkeypatch.chdir(tmp_path)

    payload = {
        "code": 0,
        "zpData": {
            "jobInfo": {
                "encryptId": "cce748e7163a064f0n180ty1FVJU",
                "jobName": "AI训练专家",
                "salaryDesc": "20-40K",
                "locationName": "北京",
                "address": "海淀区中关村",
                "experienceName": "3-5年",
                "degreeName": "本科",
                "jobTypeName": "全职",
                "showSkills": ["Python", "LLM"],
                "postDescription": "负责大模型数据与训练",
            },
            "bossInfo": {
                "name": "张先生",
                "title": "技术总监",
                "activeTimeDesc": "刚刚活跃",
                "bossOnline": True,
            },
            "brandComInfo": {
                "brandName": "智谱测试",
                "scaleName": "100-499人",
                "stageName": "B轮",
                "industryName": "人工智能",
            },
        },
    }

    res = asyncio.run(ingest_boss_payload(payload, source_keyword="AI", save_option="jsonl"))
    assert res.status == "ok"
    assert res.payload_type == "detail"
    assert res.jobs_saved == 1
    assert res.job_ids == ["cce748e7163a064f0n180ty1FVJU"]

    files = list((tmp_path / "data" / "boss" / "jsonl").glob("search_AI_contents_*.jsonl"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert record["job_id"] == "cce748e7163a064f0n180ty1FVJU"
    assert record["salary_desc"] == "20-40K"
    assert record["brand_name"] == "智谱测试"
    assert record["boss_online"] is True


def test_ingest_boss_risk_and_login_detection():
    risk_payload = {"code": 37, "message": "请完成安全验证"}
    res = asyncio.run(ingest_boss_payload(risk_payload, persist=False))
    assert res.status == "risk_blocked"
    assert res.risk_detected is True

    login_payload = {"code": 36, "message": "请先登录"}
    lres = asyncio.run(ingest_boss_payload(login_payload, persist=False))
    assert lres.status == "login_required"
    assert lres.risk_detected is True


def test_boss_search_url_and_manager_command(tmp_path):
    cfg = BossEgoAgentConfig(
        keywords=["AI工程师"],
        city="101010100",
        job_type="1901",
        salary="406",
        experience="105",
        degree="203",
        scale="304",
        stage="804",
    )
    url = build_boss_search_url("AI工程师", cfg)
    assert "city=101010100" in url
    assert "jobType=1901" in url
    assert "salary=406" in url
    assert "experience=105" in url
    assert "degree=203" in url
    assert "scale=304" in url
    assert "stage=804" in url

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.BOSS],
        engine=EngineEnum.EGO_LITE,
        keywords="AI工程师",
        max_notes_count=5,
        boss_city="101210100",
        boss_salary="405",
        boss_degree="203",
    )
    cmd = manager._build_command(req, PlatformEnum.BOSS.value)
    assert "run_boss_ego_agent.py" in cmd
    assert "--city" in cmd and "101210100" in cmd
    assert "--salary" in cmd and "405" in cmd
    assert "--degree" in cmd and "203" in cmd
