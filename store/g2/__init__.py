# -*- coding: utf-8 -*-
"""G2 store factory and structured B2B review normalization."""

from typing import Any, Dict

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    G2CsvStoreImplement,
    G2ExcelStoreImplement,
    G2JsonStoreImplement,
    G2JsonlStoreImplement,
)


class G2StoreFactory:
    STORES = {
        "csv": G2CsvStoreImplement,
        "json": G2JsonStoreImplement,
        "jsonl": G2JsonlStoreImplement,
        "excel": G2ExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = G2StoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[G2StoreFactory.create_store] Invalid save option; g2 supports csv, json, jsonl, excel"
            )
        return store_class()


async def save_g2_review(review_item: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a structured G2 software review."""
    review_id = str(review_item.get("review_id") or "").strip()
    if not review_id:
        return {}

    save_item: Dict[str, Any] = {
        "review_id": review_id,
        "product_slug": str(review_item.get("product_slug") or ""),
        "product_name": str(review_item.get("product_name") or ""),
        "rating": int(review_item.get("rating") or 0),
        "title": str(review_item.get("title") or ""),
        "pros": str(review_item.get("pros") or ""),
        "cons": str(review_item.get("cons") or ""),
        "problems_solved": str(review_item.get("problems_solved") or ""),
        "author": str(review_item.get("author") or ""),
        "author_role": str(review_item.get("author_role") or ""),
        "company_size": str(review_item.get("company_size") or ""),
        "review_time": str(review_item.get("review_time") or ""),
        "review_url": str(review_item.get("review_url") or ""),
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.g2] product={save_item['product_slug']} ({save_item['rating']}★) "
        f"review={review_id}: {(save_item['cons'] or save_item['title'])[:36]}"
    )
    await G2StoreFactory.create_store().store_content(save_item)
    return save_item
