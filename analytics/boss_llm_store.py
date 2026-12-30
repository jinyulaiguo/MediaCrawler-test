# -*- coding: utf-8 -*-
"""SQLite persistence cache for BOSS Zhipin LLM tags, norm_dictionary & insight_reports."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

DEFAULT_BOSS_LLM_DB = Path("data/boss/boss_llm_cache.db")


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, ddl: str) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS boss_job_llm_tags (
            job_id TEXT PRIMARY KEY,
            model TEXT NOT NULL,
            business_scenario TEXT NOT NULL DEFAULT '',
            pain_points_json TEXT NOT NULL DEFAULT '[]',
            role_nature TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            raw_skills_json TEXT NOT NULL DEFAULT '[]',
            clean_title TEXT NOT NULL DEFAULT '',
            seniority TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT 'v1',
            updated_at TEXT NOT NULL
        )
        """
    )
    _ensure_column(conn, "boss_job_llm_tags", "raw_skills_json", "TEXT NOT NULL DEFAULT '[]'")
    _ensure_column(conn, "boss_job_llm_tags", "clean_title", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "boss_job_llm_tags", "seniority", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "boss_job_llm_tags", "prompt_version", "TEXT NOT NULL DEFAULT 'v1'")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS norm_dictionary (
            category TEXT NOT NULL,
            domain TEXT NOT NULL DEFAULT 'ai_dev',
            raw_term TEXT NOT NULL,
            norm_term TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (category, domain, raw_term)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS insight_reports (
            report_key TEXT PRIMARY KEY,
            filter_hash TEXT NOT NULL,
            data_fingerprint TEXT NOT NULL,
            model TEXT NOT NULL,
            report_md TEXT NOT NULL,
            skill_tiers_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def get_cached_llm_tags(db_path: Path = DEFAULT_BOSS_LLM_DB) -> Dict[str, Dict[str, Any]]:
    """Return mapping job_id -> extracted tag dict."""
    if not db_path.exists():
        return {}
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT job_id, model, business_scenario, pain_points_json, role_nature, summary, "
            "raw_skills_json, clean_title, seniority, prompt_version, updated_at FROM boss_job_llm_tags"
        ).fetchall()
        result: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            pains = _safe_json_list(r["pain_points_json"])
            raw_skills = _safe_json_list(r["raw_skills_json"])
            result[r["job_id"]] = {
                "job_id": r["job_id"],
                "model": r["model"],
                "business_scenario": r["business_scenario"],
                "pain_points": pains,
                "role_nature": r["role_nature"],
                "summary": r["summary"],
                "raw_skills": raw_skills,
                "clean_title": r["clean_title"],
                "seniority": r["seniority"],
                "prompt_version": r["prompt_version"],
                "updated_at": r["updated_at"],
            }
        return result
    finally:
        conn.close()


def _safe_json_list(raw: Any) -> List[str]:
    try:
        arr = json.loads(raw or "[]")
        if isinstance(arr, list):
            return [str(x).strip() for x in arr if str(x).strip()]
    except Exception:
        pass
    return []


def upsert_llm_tags(items: List[Dict[str, Any]], db_path: Path = DEFAULT_BOSS_LLM_DB) -> int:
    """Insert or update extracted LLM tag rows into SQLite cache."""
    if not items:
        return 0
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        with conn:
            for item in items:
                pains = item.get("pain_points") or []
                if not isinstance(pains, list):
                    pains = [str(pains)]
                raw_skills = item.get("raw_skills") or []
                if not isinstance(raw_skills, list):
                    raw_skills = [str(raw_skills)]
                conn.execute(
                    """
                    INSERT INTO boss_job_llm_tags
                        (job_id, model, business_scenario, pain_points_json, role_nature, summary,
                         raw_skills_json, clean_title, seniority, prompt_version, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(job_id) DO UPDATE SET
                        model = excluded.model,
                        business_scenario = excluded.business_scenario,
                        pain_points_json = excluded.pain_points_json,
                        role_nature = excluded.role_nature,
                        summary = excluded.summary,
                        raw_skills_json = excluded.raw_skills_json,
                        clean_title = excluded.clean_title,
                        seniority = excluded.seniority,
                        prompt_version = excluded.prompt_version,
                        updated_at = excluded.updated_at
                    """,
                    (
                        str(item["job_id"]),
                        str(item.get("model") or ""),
                        str(item.get("business_scenario") or ""),
                        json.dumps([str(p).strip() for p in pains if str(p).strip()], ensure_ascii=False),
                        str(item.get("role_nature") or ""),
                        str(item.get("summary") or ""),
                        json.dumps([str(s).strip() for s in raw_skills if str(s).strip()], ensure_ascii=False),
                        str(item.get("clean_title") or ""),
                        str(item.get("seniority") or ""),
                        str(item.get("prompt_version") or "v1"),
                        now,
                    ),
                )
        return len(items)
    finally:
        conn.close()


def get_norm_dictionary(
    db_path: Path = DEFAULT_BOSS_LLM_DB,
    domain: str = "ai_dev",
) -> Dict[str, Dict[str, str]]:
    """Return nested dict: category -> {raw_term: norm_term}."""
    result: Dict[str, Dict[str, str]] = {
        "job_title": {},
        "skill": {},
        "scenario": {},
        "pain_point": {},
    }
    if not db_path.exists():
        return result
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT category, raw_term, norm_term FROM norm_dictionary WHERE domain = ?",
            (domain,),
        ).fetchall()
        for r in rows:
            result.setdefault(r["category"], {})[r["raw_term"]] = r["norm_term"]
        return result
    finally:
        conn.close()


def upsert_norm_dictionary(
    category: str,
    mapping: Dict[str, str],
    db_path: Path = DEFAULT_BOSS_LLM_DB,
    domain: str = "ai_dev",
) -> int:
    if not mapping:
        return 0
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        with conn:
            for raw_term, norm_term in mapping.items():
                rt = str(raw_term).strip()
                nt = str(norm_term).strip()
                if not rt or not nt:
                    continue
                conn.execute(
                    """
                    INSERT INTO norm_dictionary (category, domain, raw_term, norm_term, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(category, domain, raw_term) DO UPDATE SET
                        norm_term = excluded.norm_term,
                        updated_at = excluded.updated_at
                    """,
                    (category, domain, rt, nt, now),
                )
        return len(mapping)
    finally:
        conn.close()


def get_cached_insight_report(
    report_key: str,
    db_path: Path = DEFAULT_BOSS_LLM_DB,
) -> Optional[Dict[str, Any]]:
    if not db_path.exists():
        return None
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT report_key, filter_hash, data_fingerprint, model, report_md, skill_tiers_json, updated_at "
            "FROM insight_reports WHERE report_key = ?",
            (report_key,),
        ).fetchone()
        if not row:
            return None
        try:
            tiers = json.loads(row["skill_tiers_json"] or "{}")
        except Exception:
            tiers = {}
        return {
            "report_key": row["report_key"],
            "filter_hash": row["filter_hash"],
            "data_fingerprint": row["data_fingerprint"],
            "model": row["model"],
            "report_md": row["report_md"],
            "skill_tiers": tiers,
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def upsert_insight_report(
    report_key: str,
    filter_hash: str,
    data_fingerprint: str,
    model: str,
    report_md: str,
    skill_tiers: Dict[str, Any],
    db_path: Path = DEFAULT_BOSS_LLM_DB,
) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn = _connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO insight_reports
                    (report_key, filter_hash, data_fingerprint, model, report_md, skill_tiers_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_key) DO UPDATE SET
                    filter_hash = excluded.filter_hash,
                    data_fingerprint = excluded.data_fingerprint,
                    model = excluded.model,
                    report_md = excluded.report_md,
                    skill_tiers_json = excluded.skill_tiers_json,
                    updated_at = excluded.updated_at
                """,
                (
                    report_key,
                    filter_hash,
                    data_fingerprint,
                    model,
                    report_md,
                    json.dumps(skill_tiers, ensure_ascii=False),
                    now,
                ),
            )
    finally:
        conn.close()
