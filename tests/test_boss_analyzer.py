# -*- coding: utf-8 -*-
"""Unit tests for BOSS Zhipin salary cleaning, noise reporting, and insights API."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_analyzer import compute_boss_insights, parse_boss_salary
from api.main import app


def test_parse_boss_salary_formats():
    s1 = parse_boss_salary("15-25K·14薪")
    assert s1["salary_type"] == "monthly"
    assert s1["equiv_monthly_k"] == 23.33
    assert s1["annual_w"] == 28.0

    s2 = parse_boss_salary("20-30K·14-16薪")
    assert s2["salary_type"] == "monthly"
    assert s2["months"] == 15.0

    s3 = parse_boss_salary("48-72万/年")
    assert s3["salary_type"] == "monthly"
    assert s3["equiv_monthly_k"] == 50.0

    s4 = parse_boss_salary("3-5万/月")
    assert s4["salary_type"] == "monthly"
    assert s4["equiv_monthly_k"] == 40.0

    s5 = parse_boss_salary("8000-12000元/月")
    assert s5["salary_type"] == "monthly"
    assert s5["equiv_monthly_k"] == 10.0

    assert parse_boss_salary("200-300元/天")["salary_type"] == "daily"
    assert parse_boss_salary("面议")["salary_type"] == "invalid"
    # Extreme 5x spread should be rejected as invalid
    assert parse_boss_salary("8-45K")["salary_type"] == "invalid"


def test_compute_boss_insights_keeps_noise_counts_and_calculates_matrix():
    records = [
        {
            "job_id": "j1",
            "job_name": "AI Agent工程师",
            "salary_desc": "20-30K·14薪",
            "city_name": "北京",
            "experience": "3-5年",
            "skills": "Python,RAG",
            "post_description": "负责 Multi-Agent 架构与 RAG 检索增强落地",
            "boss_title": "技术总监",
            "boss_active": "刚刚活跃",
            "brand_name": "自研科技",
            "brand_scale": "100-499人",
        },
        {
            "job_id": "j2",
            "job_name": "LLM应用开发",
            "salary_desc": "18-26K",
            "city_name": "北京",
            "experience": "3-5年",
            "skills": "Python,LangChain",
            "post_description": "使用 Python 和 LangChain 构建企业知识库",
            "boss_title": "HRBP",
            "boss_active": "今日活跃",
            "brand_name": "云智软件",
            "brand_scale": "100-499人",
        },
        {
            "job_id": "j3",
            "job_name": "AI算法实习生",
            "salary_desc": "200-300元/天",
            "city_name": "北京",
            "experience": "在校/应届",
            "skills": "Python",
            "post_description": "辅助模型评测",
            "boss_title": "算法主管",
            "boss_active": "本周活跃",
            "brand_name": "星辰AI",
            "brand_scale": "20-99人",
        },
        {
            "job_id": "j4",
            "job_name": "大模型专家",
            "salary_desc": "60-90K·16薪",
            "city_name": "杭州",
            "experience": "5-10年",
            "skills": "Python",
            "post_description": "大模型解决方案",
            "boss_title": "猎头顾问",
            "boss_active": "刚刚活跃",
            "brand_name": "某大型知名互联网公司",
            "brand_scale": "10000人以上",
        },
        {
            "job_id": "j5",
            "job_name": "AI工程师",
            "salary_desc": "15-25K",
            "city_name": "上海",
            "experience": "1-3年",
            "skills": "Python",
            "post_description": "AI应用维护",
            "boss_title": "招聘经理",
            "boss_active": "半年前活跃",
            "brand_name": "老牌系统",
            "brand_scale": "500-999人",
        },
    ]

    res = compute_boss_insights(
        records,
        exclude_headhunter=True,
        active_only=True,
        min_samples=2,
        include_clean_records=True,
    )
    s = res["summary"]
    assert s["raw_total"] == 5
    assert s["headhunter_count"] == 1
    assert s["inactive_count"] == 1
    assert s["daily_or_hourly_count"] == 1
    assert s["analyzed_count"] == 3  # j1, j2, j3 (j4 headhunter & j5 inactive excluded)
    assert s["valid_salary_count"] == 2  # j1, j2 (j3 is daily)
    assert len(res["city_exp_matrix"]) == 1
    assert res["city_exp_matrix"][0]["city"] == "北京"
    assert res["city_exp_matrix"][0]["job_count"] == 2
    assert len(res["skill_quadrant"]) >= 2


def test_boss_insights_api_endpoint():
    client = TestClient(app)
    resp = client.get("/api/data/boss/insights?exclude_headhunter=true&active_only=true&min_samples=1")
    assert resp.status_code == 200
    body = resp.json()
    assert "summary" in body
    assert "city_exp_matrix" in body
    assert "skill_quadrant" in body
