# -*- coding: utf-8 -*-
"""App Store store factory and review normalization."""

from typing import Any, Dict

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    AppStoreCsvStoreImplement,
    AppStoreExcelStoreImplement,
    AppStoreJsonStoreImplement,
    AppStoreJsonlStoreImplement,
)


class AppStoreFactory:
    STORES = {
        "csv": AppStoreCsvStoreImplement,
        "json": AppStoreJsonStoreImplement,
        "jsonl": AppStoreJsonlStoreImplement,
        "excel": AppStoreExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = AppStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[AppStoreFactory.create_store] Invalid save option; appstore supports csv, json, jsonl, excel"
            )
        return store_class()


async def save_appstore_review(review_item: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a single App Store review."""
    review_id = str(review_item.get("review_id") or "").strip()
    if not review_id:
        return {}

    save_item: Dict[str, Any] = {
        "review_id": review_id,
        "app_id": str(review_item.get("app_id") or ""),
        "app_name": str(review_item.get("app_name") or ""),
        "bundle_id": str(review_item.get("bundle_id") or ""),
        "country": str(review_item.get("country") or "us"),
        "rating": int(review_item.get("rating") or 0),
        "title": str(review_item.get("title") or ""),
        "content": str(review_item.get("content") or ""),
        "author": str(review_item.get("author") or ""),
        "version": str(review_item.get("version") or ""),
        "review_time": str(review_item.get("review_time") or ""),
        "app_rating": float(review_item.get("app_rating") or 0.0),
        "app_rating_count": int(review_item.get("app_rating_count") or 0),
        "app_url": str(review_item.get("app_url") or ""),
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.appstore] app={save_item['app_name'][:24]} ({save_item['rating']}★) "
        f"review={review_id}: {save_item['title'][:30]}"
    )
    await AppStoreFactory.create_store().store_content(save_item)
    return save_item
