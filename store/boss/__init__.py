# -*- coding: utf-8 -*-
"""Boss Zhipin store factory and job normalization helpers."""

from typing import Any, Dict

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    BossCsvStoreImplement,
    BossExcelStoreImplement,
    BossJsonStoreImplement,
    BossJsonlStoreImplement,
)


class BossStoreFactory:
    STORES = {
        "csv": BossCsvStoreImplement,
        "json": BossJsonStoreImplement,
        "jsonl": BossJsonlStoreImplement,
        "excel": BossExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = BossStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[BossStoreFactory.create_store] Invalid save option; boss supports csv, json, jsonl, excel"
            )
        return store_class()


async def update_boss_job_from_detail(zp_data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a Boss Zhipin job from `/wapi/zpgeek/job/detail.json` zpData."""
    job_info = zp_data.get("jobInfo") or {}
    boss_info = zp_data.get("bossInfo") or {}
    brand_info = zp_data.get("brandComInfo") or {}

    job_id = str(job_info.get("encryptId") or "").strip()
    if not job_id:
        return {}

    skills = job_info.get("showSkills") or job_info.get("skills") or []
    if not isinstance(skills, list):
        skills = []

    save_item: Dict[str, Any] = {
        "job_id": job_id,
        "job_name": str(job_info.get("jobName") or ""),
        "salary_desc": str(job_info.get("salaryDesc") or ""),
        "city_name": str(job_info.get("locationName") or ""),
        "address": str(job_info.get("address") or ""),
        "experience": str(job_info.get("experienceName") or ""),
        "degree": str(job_info.get("degreeName") or ""),
        "job_type": str(job_info.get("jobTypeName") or ""),
        "skills": ",".join(str(s) for s in skills if s),
        "post_description": str(job_info.get("postDescription") or ""),
        "boss_name": str(boss_info.get("name") or ""),
        "boss_title": str(boss_info.get("title") or ""),
        "boss_active": str(boss_info.get("activeTimeDesc") or ""),
        "boss_online": bool(boss_info.get("bossOnline")),
        "brand_name": str(brand_info.get("brandName") or boss_info.get("brandName") or ""),
        "brand_scale": str(brand_info.get("scaleName") or ""),
        "brand_stage": str(brand_info.get("stageName") or ""),
        "brand_industry": str(brand_info.get("industryName") or ""),
        "job_url": f"https://www.zhipin.com/job_detail/{job_id}.html",
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.boss.update_boss_job_from_detail] boss job {job_id}: {save_item.get('job_name')[:40]}"
    )
    await BossStoreFactory.create_store().store_content(save_item)
    return save_item
