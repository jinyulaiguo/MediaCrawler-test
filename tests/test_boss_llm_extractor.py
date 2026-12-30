# -*- coding: utf-8 -*-
"""Unit tests for LiteLLM JD extractor, SQLite cache, and aggregated insights."""

import json
from pathlib import Path
import sys

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_analyzer import compute_boss_insights, load_boss_records
from analytics.boss_llm_extractor import extract_boss_jobs_with_llm, parse_llm_json


def test_parse_llm_json_handles_fences_and_role_fallback():
    raw = """```json
    {
      "business_scenario": "RAG知识库",
      "pain_points": ["长文档解析准确率低", "减少大模型幻觉"],
      "role_nature": "核心研发",
      "summary": "构建企业级RAG问答系统"
    }
    ```"""
    parsed = parse_llm_json(raw)
    assert parsed["business_scenario"] == "RAG知识库"
    assert len(parsed["pain_points"]) == 2
    assert parsed["role_nature"] == "核心研发"

    fallback = parse_llm_json('{"business_scenario":"通用平台/未明确","pain_points":[],"role_nature":"未知"}')
    assert fallback["role_nature"] == "业务应用"
    assert fallback["pain_points"] == []

    anchored = parse_llm_json(
        '{"business_scenario":"RAG","pain_points":[],"role_nature":"核心研发(模型训练/微调/推理底层)"}'
    )
    assert anchored["role_nature"] == "核心研发"


@pytest.mark.asyncio
async def test_extract_boss_jobs_with_llm_cache_and_key_guard(tmp_path, monkeypatch):
    jsonl_dir = tmp_path / "boss" / "jsonl"
    jsonl_dir.mkdir(parents=True)
    rows = [
        {
            "job_id": "clean_1",
            "job_name": "AI Agent工程师",
            "salary_desc": "25-35K",
            "city_name": "杭州",
            "experience": "3-5年",
            "post_description": "负责企业级RAG与智能体平台搭建，解决长文档幻觉问题",
            "boss_title": "技术总监",
            "boss_active": "刚刚活跃",
            "brand_name": "自研科技",
        },
        {
            "job_id": "hh_1",
            "job_name": "大模型专家",
            "salary_desc": "70-100K·24薪",
            "city_name": "杭州",
            "experience": "经验不限",
            "post_description": "代招",
            "boss_title": "猎头顾问",
            "boss_active": "刚刚活跃",
            "brand_name": "某大型知名公司",
        },
    ]
    (jsonl_dir / "search_AI_contents_2026-12-30.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
        encoding="utf-8",
    )

    dry = await extract_boss_jobs_with_llm(data_dir=tmp_path, dry_run=True)
    assert dry["status"] == "dry_run"
    assert dry["clean_total"] == 1
    assert dry["pending_total"] == 1

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr("analytics.boss_llm_extractor.load_dotenv", lambda **kwargs: None)
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        await extract_boss_jobs_with_llm(data_dir=tmp_path, dry_run=False)

    monkeypatch.setenv("LLM_API_KEY", "test-placeholder-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:4000/v1")
    monkeypatch.setenv("LLM_MODEL", "minimax-3.1-flash")

    calls = 0

    async def fake_extract(client, sem, cfg, job):
        nonlocal calls
        calls += 1
        return {
            "job_id": job["job_id"],
            "model": cfg.model,
            "business_scenario": "RAG知识库",
            "pain_points": ["长文档幻觉"],
            "role_nature": "核心研发",
            "summary": "企业知识库与Agent搭建",
        }

    monkeypatch.setattr("analytics.boss_llm_extractor._extract_single_job", fake_extract)

    res1 = await extract_boss_jobs_with_llm(data_dir=tmp_path, limit=10)
    assert res1["extracted"] == 1
    assert res1["pending_total"] == 0
    assert calls == 1

    # Second run skips already cached job_id
    res2 = await extract_boss_jobs_with_llm(data_dir=tmp_path, limit=10)
    assert res2["extracted"] == 0
    assert res2["already_cached"] == 1
    assert calls == 1

    # Verify compute_boss_insights picks up SQLite cache
    loaded = load_boss_records(tmp_path)
    insights = compute_boss_insights(
        loaded,
        min_samples=1,
        llm_db_path=tmp_path / "boss" / "boss_llm_cache.db",
    )
    li = insights["llm_insights"]
    assert li["extracted_count"] == 1
    assert li["pending_count"] == 0
    assert li["top_scenarios"] == [{"name": "RAG知识库", "count": 1, "job_ids": ["clean_1"]}]
    assert li["top_pain_points"] == [{"name": "长文档幻觉", "count": 1, "job_ids": ["clean_1"]}]
    assert li["role_nature_dist"] == [{"name": "核心研发", "count": 1}]
