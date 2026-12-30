# -*- coding: utf-8 -*-
"""Entity & job title normalization layer backed by SQLite norm_dictionary."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Set

import httpx

from analytics.boss_llm_extractor import clean_job_title, load_litellm_config
from analytics.boss_llm_store import (
    DEFAULT_BOSS_LLM_DB,
    get_norm_dictionary,
    upsert_norm_dictionary,
)

_IGNORE_TOKEN = "__IGNORE__"

_CATEGORY_INSTRUCTIONS: Dict[str, str] = {
    "job_title": "将岗位名称归并为少数标准岗位大类，如：AI应用开发、AI Agent研发、大模型算法、AI架构/Infra、AI解决方案/售前、AI产品经理、全栈开发。",
    "skill": (
        "将同义技术词归并为统一标准词（如 知识库/检索增强/文档问答 -> RAG，大模型微调/LoRA -> 微调，LangChain/LangGraph 保持标准英文）；"
        "注意：不同具体工具/框架（如 Milvus 与 Elasticsearch、PyTorch 与 TensorFlow）应各自保留标准名，不要过度合并为泛称。"
    ),
    "scenario": "将业务场景表述归并为10-15个标准场景大类（如 企业知识库问答、智能客服、Text-to-SQL、自动化工作流、代码助手、多模态内容生成）。",
    "pain_point": "将相似技术或业务痛点归并为简洁共性痛点标签（如 降低大模型幻觉、复杂文档解析准确率、推理延迟与成本优化）。",
}

_NORM_SYSTEM_PROMPT = (
    '你是资深AI行业数据治理专家。请严格按照规则将输入的原始词列表归并为标准词，输出合法 JSON 对象（格式：{"原始词": "标准词"}）。\n\n'
    "【硬性纪律】\n"
    "1. 完整覆盖：输入列表中的每个词都必须出现在输出 JSON 的 key 中，不得遗漏。\n"
    "2. Key 严禁修改：JSON 的 key 必须与输入列表中的原始词逐字完全一致（保留原始大小写与标点）。\n"
    "3. 优先复用：语义相同或高度近义的词，必须优先映射到【已有标准词参考】中已存在的词，严禁造近义重复词。\n"
    '4. 噪音丢弃：若原始词属于无意义的宽泛词、软技能或明显噪音（如“AI”、“人工智能”、“沟通能力”、“未明确”），统一映射为 "__IGNORE__"。'
)


def _parse_dict_json(raw_text: str) -> Dict[str, str]:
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
        return {}
    return {str(k).strip(): str(v).strip() for k, v in obj.items() if str(k).strip() and str(v).strip()}


async def _call_llm_merge(
    category: str,
    new_terms: List[str],
    existing_norm_terms: List[str],
) -> Dict[str, str]:
    cfg = load_litellm_config()
    if not cfg.api_key or cfg.api_key == "sk-your-litellm-api-key":
        raise RuntimeError(
            "未检测到有效的 LLM_API_KEY。请在本地 .env 中配置后运行归一化。"
        )
    instruction = _CATEGORY_INSTRUCTIONS.get(category, "请将同义词归并为统一标准词。")
    user_content = (
        f"归并规则: {instruction}\n"
        f"已有标准词参考（必须优先复用）: {json.dumps(existing_norm_terms[:150], ensure_ascii=False)}\n"
        f"需要归并的新词列表（共 {len(new_terms)} 个）: {json.dumps(new_terms, ensure_ascii=False)}"
    )
    payload = {
        "model": cfg.model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _NORM_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(45.0)) as client:
                resp = await client.post(f"{cfg.base_url}/chat/completions", json=payload, headers=headers)
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                content = msg.get("content") or msg.get("reasoning_content") or ""
                return _parse_dict_json(content)
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(1.0)
    raise RuntimeError(f"LLM 词典归并失败: {last_exc}")


def _collect_terms_by_category(
    jobs: Iterable[Dict[str, Any]],
    tags_map: Dict[str, Dict[str, Any]],
) -> Dict[str, Set[str]]:
    buckets: Dict[str, Set[str]] = {
        "job_title": set(),
        "skill": set(),
        "scenario": set(),
        "pain_point": set(),
    }
    for job in jobs:
        jid = str(job.get("job_id") or "")
        tag = tags_map.get(jid) or {}
        clean_title = tag.get("clean_title") or clean_job_title(str(job.get("job_name") or ""))[0]
        if clean_title:
            buckets["job_title"].add(clean_title)
        for s in tag.get("raw_skills") or []:
            if s:
                buckets["skill"].add(s)
        if tag.get("business_scenario"):
            buckets["scenario"].add(tag["business_scenario"])
        for p in tag.get("pain_points") or []:
            if p:
                buckets["pain_point"].add(p)
    return buckets


async def sync_norm_dictionary(
    jobs: List[Dict[str, Any]],
    tags_map: Dict[str, Dict[str, Any]],
    *,
    db_path: Path = DEFAULT_BOSS_LLM_DB,
    domain: str = "ai_dev",
) -> Dict[str, Any]:
    """Check local norm_dictionary and call LLM only for unseen raw terms."""
    existing = get_norm_dictionary(db_path=db_path, domain=domain)
    collected = _collect_terms_by_category(jobs, tags_map)
    added_counts: Dict[str, int] = {}

    for category, raw_set in collected.items():
        cat_map = existing.get(category, {})
        unseen = sorted(t for t in raw_set if t not in cat_map)
        if not unseen:
            added_counts[category] = 0
            continue
        norm_refs = sorted(set(cat_map.values()))
        # Process in chunks of 45 to maintain high attention & avoid truncation
        merged_total: Dict[str, str] = {}
        for i in range(0, len(unseen), 45):
            chunk = unseen[i : i + 45]
            merged = await _call_llm_merge(category, chunk, norm_refs)
            for term in chunk:
                val = merged.get(term)
                if val:
                    merged_total[term] = val
            norm_refs = sorted(
                (set(norm_refs) | set(merged_total.values())) - {_IGNORE_TOKEN}
            )
        if merged_total:
            upsert_norm_dictionary(category, merged_total, db_path=db_path, domain=domain)
        added_counts[category] = len(merged_total)

    return {"status": "completed", "added_terms": added_counts}


def normalize_job_tags(
    job: Dict[str, Any],
    tag: Optional[Dict[str, Any]],
    norm_dict: Dict[str, Dict[str, str]],
) -> Dict[str, Any]:
    """Apply norm_dictionary to a job & its extracted tag with strict per-job set() dedup."""
    tag = tag or {}
    clean_title = tag.get("clean_title") or clean_job_title(str(job.get("job_name") or ""))[0]
    title_map = norm_dict.get("job_title", {})
    norm_job_title = title_map.get(clean_title, clean_title)

    skill_map = norm_dict.get("skill", {})
    norm_skills = sorted(
        {
            mapped
            for s in (tag.get("raw_skills") or [])
            if s and (mapped := skill_map.get(s, s)) != _IGNORE_TOKEN
        }
    )

    scen_raw = str(tag.get("business_scenario") or "").strip()
    scen_map = norm_dict.get("scenario", {})
    scen_mapped = scen_map.get(scen_raw, scen_raw) if scen_raw else ""
    norm_scenario = "" if scen_mapped == _IGNORE_TOKEN else scen_mapped

    pain_map = norm_dict.get("pain_point", {})
    norm_pains = sorted(
        {
            mapped
            for p in (tag.get("pain_points") or [])
            if p and (mapped := pain_map.get(p, p)) != _IGNORE_TOKEN
        }
    )

    return {
        "norm_job_title": norm_job_title,
        "norm_skills": norm_skills,
        "norm_scenario": norm_scenario,
        "norm_pain_points": norm_pains,
    }
