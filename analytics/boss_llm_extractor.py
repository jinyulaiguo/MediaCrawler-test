# -*- coding: utf-8 -*-
"""LiteLLM-backed structured JD extractor for BOSS Zhipin."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
import httpx

from analytics.boss_llm_store import DEFAULT_BOSS_LLM_DB, get_cached_llm_tags, upsert_llm_tags

_ALLOWED_ROLE_NATURES = {"核心研发", "业务应用", "售前交付", "驻场外包"}
CURRENT_PROMPT_VERSION = "v2"

_SYSTEM_PROMPT = (
    "你是资深B端AI行业分析师。请严格基于提供的招聘JD提取结构化商业情报，输出合法JSON对象，严禁编造JD中未提及的内容：\n"
    "{\n"
    '  "raw_skills": ["仅提取具体的硬技术栈/框架/工具/算法词，最多12个（如 Python, RAG, LangGraph, vLLM, FastAPI）；复合词请拆分，严禁包含软技能或“人工智能/AI/大模型”等泛称"],\n'
    '  "business_scenario": "2-8字归类核心业务场景（如 智能客服、RAG知识库、Text-to-SQL、自动化工作流）；若JD未明确具体业务场景，统一填“通用平台/未明确”",\n'
    '  "pain_points": ["仅提取JD中明确提及的具体技术或业务卡点，最多3条，每条不超过15字；若未明确提及，必须返回空数组[]，严禁自行脑补"],\n'
    '  "role_nature": "只能选其一：核心研发(模型训练/微调/推理底层) | 业务应用(RAG/Agent/业务落地) | 售前交付(方案/POC/客户实施) | 驻场外包(含外包/派驻/人力外派)",\n'
    '  "summary": "一句话概括企业招此人的真实业务诉求与核心产出（不超过35字，去套话）"\n'
    "}"
)

_BRACKET_NOISE_RE = re.compile(r"[\(（\[【].*?[\)）\]】]")
_SENIORITY_RE = re.compile(r"(资深|高级|专家|架构师|负责人|实习生|实习|初级|P[6-9]|T\d+)")


def clean_job_title(raw_title: str) -> tuple[str, str]:
    """Strip bracket noise/city suffixes and extract seniority level."""
    text = (raw_title or "").strip()
    if not text:
        return "", ""
    m_sen = _SENIORITY_RE.search(text)
    seniority = m_sen.group(1) if m_sen else ""
    cleaned = _BRACKET_NOISE_RE.sub("", text)
    cleaned = re.split(r"[-—|]", cleaned)[0].strip()
    if seniority and cleaned.startswith(seniority) and len(cleaned) > len(seniority) + 1:
        cleaned = cleaned[len(seniority) :].strip()
    return cleaned or text, seniority


@dataclass
class LiteLLMConfig:
    base_url: str
    api_key: str
    model: str
    reduce_model: str


def load_litellm_config() -> LiteLLMConfig:
    """Load LiteLLM endpoint settings from .env / environment variables (never hardcode secrets)."""
    load_dotenv(override=False)
    base_url = (os.getenv("LLM_BASE_URL") or "http://localhost:4000/v1").strip().rstrip("/")
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    model = (os.getenv("LLM_MODEL") or "minimax-3.1-flash").strip()
    reduce_model = (os.getenv("LLM_REDUCE_MODEL") or "").strip() or model
    return LiteLLMConfig(base_url=base_url, api_key=api_key, model=model, reduce_model=reduce_model)


def parse_llm_json(raw_text: str) -> Dict[str, Any]:
    """Parse JSON object from LLM response, stripping markdown fences if present."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("LLM response JSON is not an object")
    raw_skills = obj.get("raw_skills") or []
    if not isinstance(raw_skills, list):
        raw_skills = [str(raw_skills)]
    pains = obj.get("pain_points") or []
    if not isinstance(pains, list):
        pains = [str(pains)]
    role = str(obj.get("role_nature") or "业务应用").strip()
    matched_role = next((r for r in _ALLOWED_ROLE_NATURES if role.startswith(r)), "业务应用")
    return {
        "raw_skills": [str(s).strip() for s in raw_skills if str(s).strip()][:12],
        "business_scenario": str(obj.get("business_scenario") or "").strip(),
        "pain_points": [str(p).strip() for p in pains if str(p).strip()][:3],
        "role_nature": matched_role,
        "summary": str(obj.get("summary") or "").strip(),
    }


async def _extract_single_job(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    cfg: LiteLLMConfig,
    job: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    desc = str(job.get("post_description") or "").strip()
    if not desc:
        return None
    user_prompt = (
        f"岗位名称: {job.get('job_name', '')}\n"
        f"行业: {job.get('brand_industry', '')} | 规模: {job.get('brand_scale', '')}\n"
        f"技能标签: {job.get('skills', '')}\n"
        f"职位描述:\n{desc[:2500]}"
    )
    payload = {
        "model": cfg.model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
    }
    async with sem:
        resp = await client.post(f"{cfg.base_url}/chat/completions", json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        msg = data["choices"][0]["message"]
        content = msg.get("content") or msg.get("reasoning_content") or ""
        parsed = parse_llm_json(content)
        clean_title, seniority = clean_job_title(str(job.get("job_name") or ""))
        parsed["job_id"] = str(job["job_id"])
        parsed["model"] = cfg.model
        parsed["clean_title"] = clean_title
        parsed["seniority"] = seniority
        parsed["prompt_version"] = CURRENT_PROMPT_VERSION
        return parsed


async def extract_boss_jobs_with_llm(
    *,
    data_dir: Path = Path("data"),
    db_path: Optional[Path] = None,
    limit: int = 50,
    concurrency: int = 4,
    dry_run: bool = False,
    force_reextract: bool = False,
) -> Dict[str, Any]:
    """Incrementally extract business scenarios & pain points for clean BOSS jobs."""
    from analytics.boss_analyzer import compute_boss_insights, load_boss_records

    target_db = db_path or (data_dir / "boss" / "boss_llm_cache.db")
    records = load_boss_records(data_dir)
    insights = compute_boss_insights(
        records,
        exclude_headhunter=True,
        active_only=True,
        min_samples=1,
        include_clean_records=True,
        llm_db_path=target_db,
    )
    clean_jobs: List[Dict[str, Any]] = insights.get("clean_records") or []
    cached = get_cached_llm_tags(target_db)
    pending = (
        clean_jobs
        if force_reextract
        else [j for j in clean_jobs if str(j.get("job_id") or "") not in cached]
    )
    batch = pending[: max(1, limit)] if limit > 0 else pending

    if dry_run:
        return {
            "status": "dry_run",
            "clean_total": len(clean_jobs),
            "already_cached": len(cached),
            "pending_total": len(pending),
            "planned_batch": len(batch),
            "extracted": 0,
            "failed": 0,
        }

    cfg = load_litellm_config()
    if not cfg.api_key or cfg.api_key == "sk-your-litellm-api-key":
        raise RuntimeError(
            "未检测到有效的 LLM_API_KEY。请在本地 .env 文件中配置 LLM_BASE_URL、LLM_API_KEY 与 LLM_MODEL 后重试。"
        )

    if not batch:
        return {
            "status": "completed",
            "clean_total": len(clean_jobs),
            "already_cached": len(cached),
            "pending_total": 0,
            "planned_batch": 0,
            "extracted": 0,
            "failed": 0,
        }

    sem = asyncio.Semaphore(max(1, concurrency))
    extracted_items: List[Dict[str, Any]] = []
    failed_count = 0

    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0)) as client:
        tasks = [_extract_single_job(client, sem, cfg, job) for job in batch]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception) or r is None:
                failed_count += 1
            else:
                extracted_items.append(r)

    saved = upsert_llm_tags(extracted_items, target_db)
    return {
        "status": "completed",
        "model": cfg.model,
        "clean_total": len(clean_jobs),
        "already_cached": len(cached),
        "pending_total": max(0, len(pending) - saved),
        "planned_batch": len(batch),
        "extracted": saved,
        "failed": failed_count,
    }
