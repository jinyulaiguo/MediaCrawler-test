# -*- coding: utf-8 -*-
"""Unit tests for BOSS Stage 1-4 Map-Reduce pipeline (title norm, entity dict, co-occurrence, reduce, API)."""

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_analyzer import compute_boss_insights, load_boss_records
from analytics.boss_llm_extractor import clean_job_title
from analytics.boss_llm_store import get_cached_llm_tags, get_norm_dictionary, upsert_llm_tags
from analytics.boss_normalizer import normalize_job_tags, sync_norm_dictionary
from analytics.boss_reducer import generate_boss_reduce_report
from api.main import app


def test_clean_job_title_preserves_slash_and_strips_brackets():
    assert clean_job_title("高级AI应用开发工程师（RAG方向·急招）") == ("AI应用开发工程师", "高级")
    assert clean_job_title("AI Agent 研发专家【双休】-上海") == ("AI Agent 研发专家", "专家")
    assert clean_job_title("AI算法/应用工程师") == ("AI算法/应用工程师", "")


@pytest.mark.asyncio
async def test_normalizer_dedups_and_does_not_lock_missing_terms(tmp_path, monkeypatch):
    db_path = tmp_path / "boss" / "boss_llm_cache.db"
    jobs = [
        {"job_id": "j1", "job_name": "高级AI应用开发工程师（急招）"},
        {"job_id": "j2", "job_name": "AI开发"},
    ]
    upsert_llm_tags(
        [
            {
                "job_id": "j1",
                "model": "minimax-3.1-flash",
                "raw_skills": ["RAG", "知识库", "FastAPI"],
                "business_scenario": "企业知识库问答",
                "pain_points": ["长文档解析差"],
                "role_nature": "核心研发",
                "clean_title": "AI应用开发工程师",
                "seniority": "高级",
            },
            {
                "job_id": "j2",
                "model": "minimax-3.1-flash",
                "raw_skills": ["知识库", "RAG"],
                "business_scenario": "内部文档问答",
                "pain_points": ["PDF表格识别不准"],
                "role_nature": "业务应用",
                "clean_title": "AI开发",
                "seniority": "",
            },
        ],
        db_path=db_path,
    )
    tags_map = get_cached_llm_tags(db_path)

    round_no = 0

    async def fake_merge(category, new_terms, existing_norm_terms):
        if category == "skill":
            if round_no == 0:
                # Omit "FastAPI" on first round to test partial return non-locking
                return {"知识库": "RAG", "RAG": "RAG"}
            return {"FastAPI": "FastAPI"}
        if category == "job_title":
            return {"AI应用开发工程师": "AI应用开发", "AI开发": "AI应用开发"}
        if category == "scenario":
            return {"企业知识库问答": "企业知识库", "内部文档问答": "企业知识库"}
        return {t: t for t in new_terms}

    monkeypatch.setattr("analytics.boss_normalizer._call_llm_merge", fake_merge)

    res1 = await sync_norm_dictionary(jobs, tags_map, db_path=db_path)
    assert res1["added_terms"]["skill"] == 2  # FastAPI omitted, NOT locked!

    round_no = 1
    res2 = await sync_norm_dictionary(jobs, tags_map, db_path=db_path)
    assert res2["added_terms"]["skill"] == 1  # FastAPI picked up on retry!

    nd = get_norm_dictionary(db_path)
    normed = normalize_job_tags(jobs[0], tags_map["j1"], nd)
    assert normed["norm_job_title"] == "AI应用开发"
    assert normed["norm_skills"] == ["FastAPI", "RAG"]
    assert normed["norm_scenario"] == "企业知识库"

    # Verify __IGNORE__ drops noisy skills & scenarios cleanly
    nd["skill"]["沟通能力"] = "__IGNORE__"
    nd["scenario"]["未明确"] = "__IGNORE__"
    ignored = normalize_job_tags(
        jobs[0],
        {"raw_skills": ["沟通能力", "RAG"], "business_scenario": "未明确", "pain_points": []},
        nd,
    )
    assert ignored["norm_skills"] == ["RAG"]
    assert ignored["norm_scenario"] == ""


@pytest.mark.asyncio
async def test_task_b_stratified_sampling_strip_job_ids_and_staleness(tmp_path, monkeypatch):
    jsonl_dir = tmp_path / "boss" / "jsonl"
    jsonl_dir.mkdir(parents=True)
    db_path = tmp_path / "boss" / "boss_llm_cache.db"

    rows = [
        {
            "job_id": f"j{i}",
            "job_name": "AI应用开发工程师",
            "salary_desc": f"{15 + i * 5}-{20 + i * 5}K",
            "city_name": "北京",
            "experience": "3-5年",
            "post_description": f"负责 Agent 与 RAG 架构开发 tier={i}",
            "boss_title": "技术总监",
            "boss_active": "刚刚活跃",
            "brand_name": f"公司{i}",
        }
        for i in range(1, 5)
    ]
    (jsonl_dir / "search_AI_contents_2026-12-30.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
        encoding="utf-8",
    )

    upsert_llm_tags(
        [
            {
                "job_id": f"j{i}",
                "model": "minimax-3.1-flash",
                "raw_skills": ["RAG", "FastAPI"],
                "business_scenario": "企业知识库",
                "pain_points": ["PDF解析不准"],
                "role_nature": "核心研发",
                "clean_title": "AI应用开发工程师",
            }
            for i in range(1, 5)
        ],
        db_path=db_path,
    )

    # Pre-populate norm_dictionary so sync_norm_dictionary makes 0 calls
    from analytics.boss_llm_store import upsert_norm_dictionary

    upsert_norm_dictionary("skill", {"RAG": "RAG", "FastAPI": "FastAPI"}, db_path=db_path)
    upsert_norm_dictionary("job_title", {"AI应用开发工程师": "AI应用开发"}, db_path=db_path)
    upsert_norm_dictionary("scenario", {"企业知识库": "企业知识库"}, db_path=db_path)
    upsert_norm_dictionary("pain_point", {"PDF解析不准": "PDF解析不准"}, db_path=db_path)

    captured_prompts = []

    async def fake_reduce(sys_p, user_p):
        captured_prompts.append((sys_p, user_p))
        return "### 研报输出\n内容完整", "minimax-3.1-flash"

    monkeypatch.setattr("analytics.boss_reducer._call_reduce_llm", fake_reduce)

    rep1 = await generate_boss_reduce_report(data_dir=tmp_path, db_path=db_path)
    assert rep1["status"] == "generated"
    assert len(captured_prompts) == 2  # Task A + Task B!
    # Task A prompt must NOT contain raw job_ids array
    assert '"job_ids"' not in captured_prompts[0][1]
    assert '"role_salary_stats"' in captured_prompts[0][1]
    # Task B must target normalized skill, inject dynamic salary ranges & include both low/high salaries
    assert rep1["skill_tiers"]["skill"] in ("FastAPI", "RAG")
    assert rep1["skill_tiers"]["sample_count"] == 4
    assert "37.5" in captured_prompts[1][1]
    assert "低薪档（" in captured_prompts[1][0]
    assert "高薪档（" in captured_prompts[1][0]

    # Cache hit when force=False
    rep2 = await generate_boss_reduce_report(data_dir=tmp_path, db_path=db_path, force=False)
    assert rep2["status"] == "cached"
    assert len(captured_prompts) == 2

    # Add a new job -> GET insights must mark cached_report.is_stale == True
    rows.append(
        {
            "job_id": "j5",
            "job_name": "AI应用开发工程师",
            "salary_desc": "45-55K",
            "city_name": "北京",
            "experience": "5-10年",
            "post_description": "新增高薪岗",
            "boss_title": "CTO",
            "boss_active": "刚刚活跃",
            "brand_name": "公司5",
        }
    )
    (jsonl_dir / "search_AI_contents_2026-12-30.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
        encoding="utf-8",
    )
    insights_after = compute_boss_insights(load_boss_records(tmp_path), min_samples=1, llm_db_path=db_path)
    assert insights_after["cached_report"]["is_stale"] is True


def test_post_boss_insights_reduce_api_uses_cache_by_default(tmp_path, monkeypatch):
    seen_force_flags = []

    async def fake_reduce_ep(**kwargs):
        seen_force_flags.append(kwargs.get("force"))
        return {"status": "cached", "report_md": "ok", "skill_tiers": {}}

    monkeypatch.setattr("api.routers.data.generate_boss_reduce_report", fake_reduce_ep)
    client = TestClient(app)
    resp = client.post("/api/data/boss/insights/reduce", json={"exclude_headhunter": True, "active_only": True})
    assert resp.status_code == 200
    assert seen_force_flags == [False]
