# -*- coding: utf-8 -*-
"""Reduce stage: generate global market intelligence report and top-skill tier breakdown."""

from __future__ import annotations

import asyncio
from collections import Counter
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Tuple

import httpx

from analytics.boss_analyzer import compute_boss_insights, load_boss_records
from analytics.boss_llm_extractor import load_litellm_config
from analytics.boss_llm_store import (
    DEFAULT_BOSS_LLM_DB,
    get_cached_insight_report,
    get_cached_llm_tags,
    upsert_insight_report,
)
from analytics.boss_normalizer import sync_norm_dictionary

_REPORT_LOCKS: Dict[str, asyncio.Lock] = {}


def _get_lock(report_key: str) -> asyncio.Lock:
    lock = _REPORT_LOCKS.get(report_key)
    if lock is None:
        lock = asyncio.Lock()
        _REPORT_LOCKS[report_key] = lock
    return lock


def _stratified_sample_jobs(jobs: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Sample evenly across salary spectrum (plus unpriced tail) to avoid order bias."""
    if len(jobs) <= limit:
        return jobs
    priced = sorted(
        [j for j in jobs if j.get("equiv_monthly_k") is not None],
        key=lambda x: float(x["equiv_monthly_k"]),
    )
    unpriced = [j for j in jobs if j.get("equiv_monthly_k") is None]
    if len(priced) >= limit:
        step = len(priced) / limit
        return [priced[int(i * step)] for i in range(limit)]
    return priced + unpriced[: max(0, limit - len(priced))]


def _format_tier_range(jobs: List[Dict[str, Any]]) -> str:
    vals = [float(j["equiv_monthly_k"]) for j in jobs if j.get("equiv_monthly_k") is not None]
    if not vals:
        return "无样本"
    lo, hi = round(min(vals), 1), round(max(vals), 1)
    return f"{lo}K" if lo == hi else f"{lo}-{hi}K"


def _stratified_low_mid_high(
    sorted_jobs: List[Dict[str, Any]], per_tier: int = 8
) -> Tuple[List[Dict[str, Any]], str, str, str]:
    """Pick samples from low, mid, and high tiers and return actual salary ranges."""
    n = len(sorted_jobs)
    if n <= per_tier * 3:
        third = max(1, n // 3)
        low = sorted_jobs[:third]
        mid = sorted_jobs[third : min(n, third * 2)]
        high = sorted_jobs[min(n, third * 2) :]
        return sorted_jobs, _format_tier_range(low), _format_tier_range(mid), _format_tier_range(high)

    third = n // 3
    low = sorted_jobs[:per_tier]
    mid_start = max(per_tier, third + (third - per_tier) // 2)
    mid = sorted_jobs[mid_start : mid_start + per_tier]
    high = sorted_jobs[max(mid_start + per_tier, n - per_tier) :]
    return (
        low + mid + high,
        _format_tier_range(low),
        _format_tier_range(mid),
        _format_tier_range(high),
    )


def _extract_skill_context(desc: str, skill: str, window: int = 140) -> str:
    """Extract surrounding context around skill mentions or fallback to requirements section."""
    text = (desc or "").strip()
    if not text:
        return ""
    tokens = [t.strip() for t in re.split(r"[/\s]+", skill) if len(t.strip()) >= 2]
    for tok in [skill] + tokens:
        idx = text.lower().find(tok.lower())
        if idx != -1:
            start = max(0, idx - window)
            end = min(len(text), idx + len(tok) + window)
            return text[start:end].strip()
    m = re.search(r"(?:任职要求|岗位要求|职位要求|能力要求)[:：\s]*", text)
    if m:
        return text[m.start() : m.start() + window * 2].strip()
    return text[-window * 2 :].strip()


async def _call_reduce_llm(system_prompt: str, user_prompt: str) -> tuple[str, str]:
    cfg = load_litellm_config()
    if not cfg.api_key or cfg.api_key == "sk-your-litellm-api-key":
        raise RuntimeError(
            "未检测到有效的 LLM_API_KEY。请在本地 .env 文件中配置后生成深度研报。"
        )
    model = cfg.reduce_model or cfg.model
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0)) as client:
        resp = await client.post(f"{cfg.base_url}/chat/completions", json=payload, headers=headers)
        resp.raise_for_status()
        msg = resp.json()["choices"][0]["message"]
        text = (msg.get("content") or msg.get("reasoning_content") or "").strip()
        if not text:
            raise RuntimeError("LiteLLM 返回了空内容，请检查模型响应或配额")
        return text, model


async def generate_boss_reduce_report(
    *,
    data_dir: Path = Path("data"),
    db_path: Path = DEFAULT_BOSS_LLM_DB,
    exclude_headhunter: bool = True,
    active_only: bool = True,
    min_samples: int = 1,
    force: bool = False,
) -> Dict[str, Any]:
    """Run Reduce stage with dictionary sync, single-flight lock, and Task A/B."""
    records = load_boss_records(data_dir)
    insights = compute_boss_insights(
        records,
        exclude_headhunter=exclude_headhunter,
        active_only=active_only,
        min_samples=min_samples,
        include_clean_records=True,
        llm_db_path=db_path,
    )
    if insights["summary"]["analyzed_count"] == 0:
        raise RuntimeError("当前筛选条件下没有可供分析的有效岗位，请先采集或调整筛选条件。")

    filter_hash = insights["filter_hash"]
    report_key = f"boss_{filter_hash}"

    async with _get_lock(report_key):
        # Sync norm dictionary automatically if there are extracted tags with unseen terms
        tags_map = get_cached_llm_tags(db_path)
        if tags_map:
            clean_jobs = insights.get("clean_records") or []
            norm_res = await sync_norm_dictionary(clean_jobs, tags_map, db_path=db_path)
            if sum(norm_res.get("added_terms", {}).values()) > 0:
                insights = compute_boss_insights(
                    records,
                    exclude_headhunter=exclude_headhunter,
                    active_only=active_only,
                    min_samples=min_samples,
                    llm_db_path=db_path,
                )

        data_fp = insights["data_fingerprint"]
        if not force:
            cached = get_cached_insight_report(report_key, db_path)
            if cached and cached.get("data_fingerprint") == data_fp:
                return {"status": "cached", "is_stale": False, **cached}

        job_map = insights.get("job_details_map") or {}
        sampled_jobs = _stratified_sample_jobs(list(job_map.values()), limit=60)
        compact_jobs: List[Dict[str, Any]] = [
            {
                "role": j.get("norm_job_title"),
                "city": j.get("city_name"),
                "exp": j.get("experience"),
                "monthly_k": j.get("equiv_monthly_k"),
                "skills": j.get("norm_skills") or j.get("regex_skills") or [],
                "scenario": j.get("business_scenario"),
                "pains": j.get("pain_points"),
                "summary": j.get("summary") or str(j.get("post_description") or "")[:180],
            }
            for j in sampled_jobs
        ]

        # Strip job_ids before sending to LLM to save tokens
        hard_stats = {
            "summary": insights["summary"],
            "city_exp_matrix": insights["city_exp_matrix"][:15],
            "role_salary_stats": (insights.get("role_salary_stats") or [])[:10],
            "skill_quadrant": insights["skill_quadrant"][:12],
            "skill_cooccurrence": (insights.get("skill_cooccurrence") or [])[:8],
            "top_scenarios": [
                {"name": s["name"], "count": s["count"]}
                for s in insights["llm_insights"]["top_scenarios"][:8]
            ],
            "top_pain_points": [
                {"name": p["name"], "count": p["count"]}
                for p in insights["llm_insights"]["top_pain_points"][:8]
            ],
        }

        sys_a = (
            "你是资深的 AI 行业招聘与商业情报分析师。请严格基于 User Prompt 提供的【确定性统计指标】与【分层抽样明细】，输出结构化 Markdown 研报。\n\n"
            "【硬性纪律】\n"
            "1. 严禁编造任何未出现的数字或岗位；所有结论必须引用输入中的具体指标（如 P25/中位数/P75、技能溢价率、共现次数）或样本中的真实场景/痛点作为证据。\n"
            "2. 若某维度样本量过少无法支撑结论，直接说明“样本不足”，严禁强行脑补行业通识。\n"
            "3. 语言克制、锋利、去套话，总字数控制在 900 字以内。\n\n"
            "【输出结构】\n"
            "### 1. 高薪分水岭对比（高薪岗 ≥ P75 vs 普通岗 ≤ 中位数）\n"
            "- 用具体数据对比两档岗位在技能组合、业务场景深度和核心痛点上的实质差异，指出“入行标配技能”与“真正带来高薪溢价的稀缺能力”。\n\n"
            "### 2. 企业真实落地成熟度\n"
            "- 结合样本中的 `scenario` 与 `pains`，判断当前企业整体处于 Demo 验证期还是生产深水区，并列出 2-3 个最具代表性的工程/业务卡点。\n\n"
            "### 3. 行动建议\n"
            "- **求职者**：明确给出“保底必会”与“冲击高薪（P75+）的差异化突破点”。\n"
            "- **AI 工具/创业切入点**：严格从 Top 高频痛点中挑选 1-2 个最具共性的卡点，说明可切入的具体工具形态与目标客户特征（严禁泛泛而谈）。"
        )
        user_a = (
            f"硬指标摘要:\n{json.dumps(hard_stats, ensure_ascii=False)}\n\n"
            f"分层抽样岗位（共 {len(compact_jobs)} 条）:\n{json.dumps(compact_jobs, ensure_ascii=False)}"
        )
        report_md, used_model = await _call_reduce_llm(sys_a, user_a)

        # Task B: Top 1 skill capability tier breakdown using the same skill namespace
        skill_tiers: Dict[str, Any] = {}
        norm_counter: Counter = Counter()
        for j in job_map.values():
            for sk in j.get("norm_skills") or []:
                norm_counter[sk] += 1

        if norm_counter:
            top_skill = norm_counter.most_common(1)[0][0]
            skill_field = "norm_skills"
        else:
            regex_counter: Counter = Counter()
            for j in job_map.values():
                for sk in j.get("regex_skills") or []:
                    regex_counter[sk] += 1
            top_skill = regex_counter.most_common(1)[0][0] if regex_counter else ""
            skill_field = "regex_skills"

        if top_skill:
            matched_jobs = [
                j
                for j in job_map.values()
                if top_skill in (j.get(skill_field) or []) and j.get("equiv_monthly_k") is not None
            ]
            matched_jobs.sort(key=lambda x: float(x["equiv_monthly_k"]))
            if matched_jobs:
                sampled_tier_jobs, low_range, mid_range, high_range = _stratified_low_mid_high(
                    matched_jobs, per_tier=8
                )
                tier_samples = [
                    {
                        "monthly_k": j["equiv_monthly_k"],
                        "exp": j["experience"],
                        "skills": j.get("norm_skills") or j.get("regex_skills") or [],
                        "pains": j.get("pain_points") or [],
                        "summary": j.get("summary") or "",
                        "context": _extract_skill_context(str(j.get("post_description") or ""), top_skill),
                    }
                    for j in sampled_tier_jobs
                ]
                sys_b = (
                    f"请严格基于下方分层抽样的岗位样本，拆解技能「{top_skill}」在以下三个薪资档位中的真实能力要求梯度：\n"
                    f"- 低薪档（{low_range}）\n"
                    f"- 中薪档（{mid_range}）\n"
                    f"- 高薪档（{high_range}）\n\n"
                    "【要求】\n"
                    "1. 输出为 3 条 Markdown 列表，每条必须明确点出该档位的核心考核焦点，以及相比上一档位的“能力跃迁点”（例如从“会调框架”跃迁到“效果调优/架构治理”）。\n"
                    "2. 仅依据样本内容提炼，不要编造样本未提及的技术名词；若某档位样本不足 2 条，直接标注“样本不足”。\n"
                    "3. 全文不超过 350 字，直奔主题，不要写开头和结尾总结。"
                )
                tier_md, _ = await _call_reduce_llm(sys_b, json.dumps(tier_samples, ensure_ascii=False))
                skill_tiers = {
                    "skill": top_skill,
                    "sample_count": len(matched_jobs),
                    "breakdown_md": tier_md,
                }

        upsert_insight_report(
            report_key=report_key,
            filter_hash=filter_hash,
            data_fingerprint=data_fp,
            model=used_model,
            report_md=report_md,
            skill_tiers=skill_tiers,
            db_path=db_path,
        )
        saved = get_cached_insight_report(report_key, db_path) or {}
        return {"status": "generated", "is_stale": False, **saved}
