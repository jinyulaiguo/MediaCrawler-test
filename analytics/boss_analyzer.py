# -*- coding: utf-8 -*-
"""BOSS 直聘招聘数据清洗、降噪统计与技能溢价分析引擎。"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from analytics.boss_llm_store import (
    DEFAULT_BOSS_LLM_DB,
    get_cached_insight_report,
    get_cached_llm_tags,
    get_norm_dictionary,
)
from analytics.boss_normalizer import normalize_job_tags

_EXPERIENCE_ORDER: Dict[str, int] = {
    "在校/应届": 1,
    "应届生": 1,
    "1年以内": 2,
    "1-3年": 3,
    "3-5年": 4,
    "5-10年": 5,
    "10年以上": 6,
    "经验不限": 7,
}

_HEADHUNTER_TITLE_RE = re.compile(r"(猎头|猎聘|招聘顾问|寻访|人才顾问)", re.IGNORECASE)
_MASKED_BRAND_RE = re.compile(r"^某.{1,16}(公司|企业|集团|大厂|互联网)$")
_INACTIVE_RE = re.compile(r"(半年|2个月|3个月|4个月|5个月|年前)")

_DEFAULT_SKILL_KEYWORDS: List[Tuple[str, str]] = [
    ("Python", r"\bpython\b"),
    ("Agent / 智能体", r"(?:ai\s*agent|multi[- ]?agent|\bagent\b|智能体)"),
    ("Multi-Agent", r"multi[- ]?agent|多智能体"),
    ("RAG", r"\brag\b|检索增强"),
    ("LangChain", r"langchain|langgraph"),
    ("LlamaIndex", r"llamaindex"),
    ("Prompt Engineering", r"\bprompt\b|提示词"),
    ("Dify / Coze", r"\b(dify|coze)\b"),
    ("MCP", r"\bmcp\b|model context protocol"),
    ("微调 / Fine-tuning", r"fine[- ]?tun|lora|sft|微调"),
    ("推理优化 / vLLM", r"\b(vllm|tensorrt|triton|lmdeploy)\b|推理优化|量化"),
    ("PyTorch", r"pytorch"),
    ("CUDA / 异构计算", r"\bcuda\b"),
    ("FastAPI", r"fastapi"),
    ("Docker / K8s", r"\b(docker|kubernetes|k8s)\b"),
    ("TypeScript / 前端", r"typescript|react|next\.js"),
    ("向量数据库", r"\b(milvus|qdrant|chroma|pinecone|pgvector)\b|向量数据库"),
    ("Java / Go", r"\b(java|golang)\b|\bgo语言\b"),
]


def _build_monthly_result(min_k: float, max_k: float, months: float) -> Dict[str, Any]:
    if min_k <= 0 or max_k < min_k or max_k > min_k * 3.0:
        return {"salary_type": "invalid", "min_k": np.nan, "max_k": np.nan, "months": np.nan, "mid_monthly_k": np.nan, "equiv_monthly_k": np.nan, "annual_w": np.nan}
    mid_k = (min_k + max_k) / 2.0
    equiv_k = mid_k * months / 12.0
    if equiv_k < 3.0 or equiv_k > 200.0:
        return {"salary_type": "invalid", "min_k": np.nan, "max_k": np.nan, "months": np.nan, "mid_monthly_k": np.nan, "equiv_monthly_k": np.nan, "annual_w": np.nan}
    annual_w = mid_k * months / 10.0
    return {
        "salary_type": "monthly",
        "min_k": round(min_k, 2),
        "max_k": round(max_k, 2),
        "months": round(months, 1),
        "mid_monthly_k": round(mid_k, 2),
        "equiv_monthly_k": round(equiv_k, 2),
        "annual_w": round(annual_w, 2),
    }


def parse_boss_salary(salary_str: Any) -> Dict[str, Any]:
    """Parse BOSS Zhipin salary text into normalized 12-month equivalent K & annual W."""
    empty = {
        "salary_type": "invalid",
        "min_k": np.nan,
        "max_k": np.nan,
        "months": np.nan,
        "mid_monthly_k": np.nan,
        "equiv_monthly_k": np.nan,
        "annual_w": np.nan,
    }
    if not isinstance(salary_str, str) or not salary_str.strip():
        return empty

    text = (
        salary_str.strip()
        .replace(" ", "")
        .replace("～", "-")
        .replace("~", "-")
        .replace("—", "-")
    )

    # 1. K 薪: 15-25K·14薪, 25-40K·14-16薪, 18-30K
    m_k = re.match(
        r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)[kK](?:[·•\*](\d+)(?:-(\d+))?薪)?$",
        text,
    )
    if m_k:
        min_k = float(m_k.group(1))
        max_k = float(m_k.group(2))
        if m_k.group(3) and m_k.group(4):
            months = (float(m_k.group(3)) + float(m_k.group(4))) / 2.0
        elif m_k.group(3):
            months = float(m_k.group(3))
        else:
            months = 12.0
        return _build_monthly_result(min_k, max_k, months)

    # 2. 万/年: 40-70万/年 or 40-70W/年
    m_wy = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)[万wW]/年$", text)
    if m_wy:
        min_k = float(m_wy.group(1)) * 10.0 / 12.0
        max_k = float(m_wy.group(2)) * 10.0 / 12.0
        return _build_monthly_result(min_k, max_k, 12.0)

    # 3. 万/月: 3-5万/月
    m_wm = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)[万wW]/月$", text)
    if m_wm:
        min_k = float(m_wm.group(1)) * 10.0
        max_k = float(m_wm.group(2)) * 10.0
        return _build_monthly_result(min_k, max_k, 12.0)

    # 4. 元/月: 8000-12000元/月
    m_ym = re.match(r"^(\d+)-(\d+)元/月$", text)
    if m_ym:
        min_k = float(m_ym.group(1)) / 1000.0
        max_k = float(m_ym.group(2)) / 1000.0
        return _build_monthly_result(min_k, max_k, 12.0)

    # 5. 元/天 or 元/时 (实习/兼职)
    m_day = re.match(r"^(\d+)-(\d+)元/(天|时)$", text)
    if m_day:
        return {
            "salary_type": "daily" if m_day.group(3) == "天" else "hourly",
            "min_k": round(float(m_day.group(1)) / 1000.0, 3),
            "max_k": round(float(m_day.group(2)) / 1000.0, 3),
            "months": np.nan,
            "mid_monthly_k": np.nan,
            "equiv_monthly_k": np.nan,
            "annual_w": np.nan,
        }

    return empty


def is_headhunter_row(row: Dict[str, Any]) -> bool:
    title = str(row.get("boss_title") or "")
    brand = str(row.get("brand_name") or "").strip()
    industry = str(row.get("brand_industry") or "")
    if _HEADHUNTER_TITLE_RE.search(title):
        return True
    if _MASKED_BRAND_RE.match(brand):
        return True
    if "人力资源" in industry or "猎头" in industry:
        return True
    return False


def is_inactive_row(row: Dict[str, Any]) -> bool:
    active = str(row.get("boss_active") or "").strip()
    if not active:
        return True
    return bool(_INACTIVE_RE.search(active))


def load_boss_records(data_dir: Path) -> List[Dict[str, Any]]:
    """Load all crawled BOSS Zhipin content records from data/boss/{jsonl,json,csv}."""
    boss_dir = data_dir / "boss"
    if not boss_dir.exists():
        return []

    records: List[Dict[str, Any]] = []
    seen_job_ids = set()

    for sub, ext in (("jsonl", ".jsonl"), ("json", ".json"), ("csv", ".csv")):
        sub_dir = boss_dir / sub
        if not sub_dir.exists():
            continue
        for fp in sorted(sub_dir.glob(f"*_contents_*{ext}")):
            try:
                if ext == ".jsonl":
                    with open(fp, "r", encoding="utf-8") as f:
                        for line in f:
                            s = line.strip()
                            if not s:
                                continue
                            obj = json.loads(s)
                            if isinstance(obj, dict):
                                jid = str(obj.get("job_id") or "").strip()
                                if jid and jid not in seen_job_ids:
                                    seen_job_ids.add(jid)
                                    records.append(obj)
                elif ext == ".json":
                    with open(fp, "r", encoding="utf-8") as f:
                        arr = json.load(f)
                        if isinstance(arr, list):
                            for obj in arr:
                                if isinstance(obj, dict):
                                    jid = str(obj.get("job_id") or "").strip()
                                    if jid and jid not in seen_job_ids:
                                        seen_job_ids.add(jid)
                                        records.append(obj)
                elif ext == ".csv":
                    with open(fp, "r", encoding="utf-8") as f:
                        for obj in csv.DictReader(f):
                            jid = str(obj.get("job_id") or "").strip()
                            if jid and jid not in seen_job_ids:
                                seen_job_ids.add(jid)
                                records.append(obj)
            except Exception:
                continue
    return records


def compute_data_fingerprint(
    raw_total: int,
    analyzed_count: int,
    valid_salary_count: int,
    extracted_count: int,
    median_monthly_k: Optional[float],
) -> str:
    raw = (
        f"raw={raw_total}|an={analyzed_count}|val={valid_salary_count}|"
        f"ext={extracted_count}|med={median_monthly_k}"
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def compute_boss_insights(
    records: List[Dict[str, Any]],
    *,
    exclude_headhunter: bool = True,
    active_only: bool = True,
    min_samples: int = 3,
    include_clean_records: bool = False,
    llm_db_path: Optional[Path] = DEFAULT_BOSS_LLM_DB,
) -> Dict[str, Any]:
    """Clean BOSS records and return structured market, salary, and skill premium insights."""
    if not records:
        return {
            "summary": {
                "raw_total": 0,
                "dedup_total": 0,
                "duplicate_removed": 0,
                "headhunter_count": 0,
                "inactive_count": 0,
                "daily_or_hourly_count": 0,
                "invalid_salary_count": 0,
                "analyzed_count": 0,
                "valid_salary_count": 0,
                "median_monthly_k": None,
                "p25_monthly_k": None,
                "p75_monthly_k": None,
                "median_annual_w": None,
            },
            "city_exp_matrix": [],
            "scale_stats": [],
            "role_salary_stats": [],
            "skill_quadrant": [],
            "skill_cooccurrence": [],
            "llm_insights": {
                "extracted_count": 0,
                "pending_count": 0,
                "top_scenarios": [],
                "top_pain_points": [],
                "role_nature_dist": [],
            },
            "job_details_map": {},
            "cached_report": None,
            "filter_hash": "",
            "clean_records": [] if include_clean_records else None,
        }

    raw_total = len(records)
    df = pd.DataFrame(records)
    for col in (
        "job_id",
        "job_name",
        "salary_desc",
        "city_name",
        "experience",
        "degree",
        "skills",
        "post_description",
        "boss_title",
        "boss_active",
        "brand_name",
        "brand_scale",
        "brand_stage",
        "brand_industry",
    ):
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].fillna("").astype(str).str.strip()

    # Business deduplication: brand + job_name + city_name
    df["_dedup_key"] = (
        df["brand_name"].str.lower()
        + "|"
        + df["job_name"].str.lower()
        + "|"
        + df["city_name"].str.lower()
    )
    df_dedup = df.drop_duplicates(subset=["_dedup_key"]).copy()
    dedup_total = len(df_dedup)
    duplicate_removed = raw_total - dedup_total

    # Noise tagging (always counted so report shows exact category counts!)
    df_dedup["is_headhunter"] = [is_headhunter_row(r) for r in df_dedup.to_dict("records")]
    df_dedup["is_inactive"] = [is_inactive_row(r) for r in df_dedup.to_dict("records")]

    parsed = df_dedup["salary_desc"].apply(parse_boss_salary).apply(pd.Series)
    df_dedup = pd.concat([df_dedup.reset_index(drop=True), parsed.reset_index(drop=True)], axis=1)

    headhunter_count = int(df_dedup["is_headhunter"].sum())
    inactive_count = int(df_dedup["is_inactive"].sum())
    daily_or_hourly_count = int(df_dedup["salary_type"].isin(["daily", "hourly"]).sum())
    invalid_salary_count = int((df_dedup["salary_type"] == "invalid").sum())

    # Apply analysis filters
    mask = pd.Series(True, index=df_dedup.index)
    if exclude_headhunter:
        mask &= ~df_dedup["is_headhunter"]
    if active_only:
        mask &= ~df_dedup["is_inactive"]

    analyzed_df = df_dedup[mask].copy()
    analyzed_count = len(analyzed_df)

    monthly_df = analyzed_df[analyzed_df["salary_type"] == "monthly"].copy()
    valid_salary_count = len(monthly_df)

    if valid_salary_count > 0:
        overall_median = float(monthly_df["equiv_monthly_k"].median())
        overall_p25 = float(np.percentile(monthly_df["equiv_monthly_k"], 25))
        overall_p75 = float(np.percentile(monthly_df["equiv_monthly_k"], 75))
        overall_annual = float(monthly_df["annual_w"].median())
    else:
        overall_median = overall_p25 = overall_p75 = overall_annual = None

    # 1. City x Experience matrix
    city_exp_matrix: List[Dict[str, Any]] = []
    if valid_salary_count > 0:
        monthly_df["experience_norm"] = monthly_df["experience"].replace("", "经验不限")
        monthly_df["city_norm"] = monthly_df["city_name"].replace("", "未知城市")
        grp = (
            monthly_df.groupby(["city_norm", "experience_norm"])
            .agg(
                job_count=("equiv_monthly_k", "count"),
                p25_monthly_k=("equiv_monthly_k", lambda x: float(np.percentile(x, 25))),
                median_monthly_k=("equiv_monthly_k", "median"),
                p75_monthly_k=("equiv_monthly_k", lambda x: float(np.percentile(x, 75))),
                median_annual_w=("annual_w", "median"),
            )
            .reset_index()
        )
        grp = grp[grp["job_count"] >= max(1, min_samples)].copy()
        grp["exp_rank"] = grp["experience_norm"].map(lambda x: _EXPERIENCE_ORDER.get(x, 99))
        grp = grp.sort_values(by=["city_norm", "exp_rank", "median_monthly_k"], ascending=[True, True, False])
        for row in grp.to_dict("records"):
            city_exp_matrix.append(
                {
                    "city": row["city_norm"],
                    "experience": row["experience_norm"],
                    "job_count": int(row["job_count"]),
                    "p25_monthly_k": round(float(row["p25_monthly_k"]), 1),
                    "median_monthly_k": round(float(row["median_monthly_k"]), 1),
                    "p75_monthly_k": round(float(row["p75_monthly_k"]), 1),
                    "median_annual_w": round(float(row["median_annual_w"]), 1),
                }
            )

    # 2. Company scale stats
    scale_stats: List[Dict[str, Any]] = []
    if valid_salary_count > 0:
        monthly_df["scale_norm"] = monthly_df["brand_scale"].replace("", "未知规模")
        sgrp = (
            monthly_df.groupby("scale_norm")
            .agg(
                job_count=("equiv_monthly_k", "count"),
                median_monthly_k=("equiv_monthly_k", "median"),
            )
            .reset_index()
            .sort_values(by="job_count", ascending=False)
        )
        for row in sgrp.to_dict("records"):
            scale_stats.append(
                {
                    "brand_scale": row["scale_norm"],
                    "job_count": int(row["job_count"]),
                    "median_monthly_k": round(float(row["median_monthly_k"]), 1),
                }
            )

    # 3. Skill frequency & salary premium quadrant
    skill_quadrant: List[Dict[str, Any]] = []
    if analyzed_count > 0:
        corpus = (
            analyzed_df["skills"] + " " + analyzed_df["job_name"] + " " + analyzed_df["post_description"]
        ).tolist()
        salaries = analyzed_df["equiv_monthly_k"].tolist()
        salary_types = analyzed_df["salary_type"].tolist()

        for skill_name, pattern in _DEFAULT_SKILL_KEYWORDS:
            regex = re.compile(pattern, re.IGNORECASE)
            matched_count = 0
            matched_salaries: List[float] = []
            for idx, text in enumerate(corpus):
                if regex.search(text):
                    matched_count += 1
                    if salary_types[idx] == "monthly" and pd.notna(salaries[idx]):
                        matched_salaries.append(float(salaries[idx]))
            if matched_count == 0:
                continue
            rate_pct = round(matched_count * 100.0 / analyzed_count, 1)
            skill_med: Optional[float] = (
                round(float(np.median(matched_salaries)), 1) if matched_salaries else None
            )
            premium_pct: Optional[float] = (
                round((skill_med - overall_median) * 100.0 / overall_median, 1)
                if (skill_med is not None and overall_median)
                else None
            )
            high_freq = rate_pct >= 25.0
            high_pay = (premium_pct or 0.0) >= 5.0
            if high_freq and high_pay:
                quadrant = "高需求高薪 (核心竞争力)"
            elif high_freq and not high_pay:
                quadrant = "高需求中薪 (入行标配)"
            elif not high_freq and high_pay:
                quadrant = "低需求高薪 (稀缺专家)"
            else:
                quadrant = "边缘 / 通用技能"

            skill_quadrant.append(
                {
                    "skill": skill_name,
                    "job_count": matched_count,
                    "rate_pct": rate_pct,
                    "median_monthly_k": skill_med,
                    "premium_pct": premium_pct,
                    "quadrant": quadrant,
                }
            )
        skill_quadrant.sort(key=lambda x: (x["job_count"], x["premium_pct"] or -999), reverse=True)

    # 4. Normalization + Skill Co-occurrence + LLM Insights + Traceability
    cached_tags = get_cached_llm_tags(llm_db_path) if llm_db_path else {}
    norm_dict = get_norm_dictionary(llm_db_path) if llm_db_path else {}

    scenario_counter: Counter = Counter()
    scenario_job_ids: Dict[str, List[str]] = defaultdict(list)
    pain_counter: Counter = Counter()
    pain_job_ids: Dict[str, List[str]] = defaultdict(list)
    role_counter: Counter = Counter()
    llm_cooccur_counter: Counter = Counter()
    regex_cooccur_counter: Counter = Counter()
    role_salaries: Dict[str, List[float]] = defaultdict(list)
    role_counts: Counter = Counter()
    job_details_map: Dict[str, Dict[str, Any]] = {}
    extracted_count = 0
    has_any_llm_skills = False

    compiled_skill_regexes = [(name, re.compile(pat, re.IGNORECASE)) for name, pat in _DEFAULT_SKILL_KEYWORDS]

    for row in analyzed_df.to_dict("records"):
        jid = str(row.get("job_id") or "")
        tag = cached_tags.get(jid)
        normed = normalize_job_tags(row, tag, norm_dict)
        is_monthly = row.get("salary_type") == "monthly" and pd.notna(row.get("equiv_monthly_k"))
        equiv_k = round(float(row["equiv_monthly_k"]), 1) if is_monthly else None

        norm_title = normed["norm_job_title"] or row.get("job_name", "")
        if norm_title:
            role_counts[norm_title] += 1
            if equiv_k is not None:
                role_salaries[norm_title].append(equiv_k)

        full_text = f"{row.get('skills', '')} {row.get('job_name', '')} {row.get('post_description', '')}"
        regex_skills = sorted({name for name, rx in compiled_skill_regexes if rx.search(full_text)})
        llm_skills = sorted(set(normed["norm_skills"]))
        if llm_skills:
            has_any_llm_skills = True
            for a, b in combinations(llm_skills, 2):
                llm_cooccur_counter[(a, b)] += 1
        for a, b in combinations(regex_skills, 2):
            regex_cooccur_counter[(a, b)] += 1

        if tag:
            extracted_count += 1
            scen = normed["norm_scenario"]
            if scen:
                scenario_counter[scen] += 1
                scenario_job_ids[scen].append(jid)
            for p in normed["norm_pain_points"]:
                pain_counter[p] += 1
                pain_job_ids[p].append(jid)
            if tag.get("role_nature"):
                role_counter[tag["role_nature"]] += 1

        job_details_map[jid] = {
            "job_id": jid,
            "job_name": row.get("job_name", ""),
            "norm_job_title": norm_title,
            "brand_name": row.get("brand_name", ""),
            "city_name": row.get("city_name", ""),
            "experience": row.get("experience", ""),
            "salary_desc": row.get("salary_desc", ""),
            "equiv_monthly_k": equiv_k,
            "boss_active": row.get("boss_active", ""),
            "job_url": row.get("job_url", ""),
            "norm_skills": llm_skills,
            "regex_skills": regex_skills,
            "business_scenario": normed["norm_scenario"],
            "pain_points": normed["norm_pain_points"],
            "summary": (tag or {}).get("summary", ""),
            "post_description": str(row.get("post_description") or "")[:1200],
        }

    role_salary_stats = [
        {
            "role": rname,
            "job_count": cnt,
            "median_monthly_k": round(float(np.median(role_salaries[rname])), 1)
            if role_salaries[rname]
            else None,
        }
        for rname, cnt in role_counts.most_common(12)
        if cnt >= max(1, min_samples)
    ]

    active_cooccur = llm_cooccur_counter if has_any_llm_skills else regex_cooccur_counter
    skill_cooccurrence = [
        {"pair": f"{a} + {b}", "skills": [a, b], "count": cnt}
        for (a, b), cnt in active_cooccur.most_common(10)
    ]

    llm_insights = {
        "extracted_count": extracted_count,
        "pending_count": max(0, analyzed_count - extracted_count),
        "top_scenarios": [
            {"name": k, "count": v, "job_ids": scenario_job_ids[k]}
            for k, v in scenario_counter.most_common(10)
        ],
        "top_pain_points": [
            {"name": k, "count": v, "job_ids": pain_job_ids[k]}
            for k, v in pain_counter.most_common(12)
        ],
        "role_nature_dist": [{"name": k, "count": v} for k, v in role_counter.most_common()],
    }

    filter_key_raw = f"eh={exclude_headhunter}|ao={active_only}"
    filter_hash = hashlib.sha1(filter_key_raw.encode("utf-8")).hexdigest()[:12]
    data_fp = compute_data_fingerprint(
        raw_total,
        analyzed_count,
        valid_salary_count,
        extracted_count,
        round(overall_median, 1) if overall_median is not None else None,
    )
    cached_report = (
        get_cached_insight_report(f"boss_{filter_hash}", llm_db_path) if llm_db_path else None
    )
    if cached_report is not None:
        cached_report["is_stale"] = cached_report.get("data_fingerprint") != data_fp

    clean_records: Optional[List[Dict[str, Any]]] = None
    if include_clean_records:
        export_cols = [
            c
            for c in analyzed_df.columns
            if not c.startswith("_")
        ]
        clean_records = analyzed_df[export_cols].to_dict("records")

    return {
        "summary": {
            "raw_total": raw_total,
            "dedup_total": dedup_total,
            "duplicate_removed": duplicate_removed,
            "headhunter_count": headhunter_count,
            "inactive_count": inactive_count,
            "daily_or_hourly_count": daily_or_hourly_count,
            "invalid_salary_count": invalid_salary_count,
            "analyzed_count": analyzed_count,
            "valid_salary_count": valid_salary_count,
            "median_monthly_k": round(overall_median, 1) if overall_median is not None else None,
            "p25_monthly_k": round(overall_p25, 1) if overall_p25 is not None else None,
            "p75_monthly_k": round(overall_p75, 1) if overall_p75 is not None else None,
            "median_annual_w": round(overall_annual, 1) if overall_annual is not None else None,
        },
        "city_exp_matrix": city_exp_matrix,
        "scale_stats": scale_stats,
        "role_salary_stats": role_salary_stats,
        "skill_quadrant": skill_quadrant,
        "skill_cooccurrence": skill_cooccurrence,
        "llm_insights": llm_insights,
        "job_details_map": job_details_map,
        "cached_report": cached_report,
        "filter_hash": filter_hash,
        "data_fingerprint": data_fp,
        "clean_records": clean_records,
    }
