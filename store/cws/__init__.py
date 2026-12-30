# -*- coding: utf-8 -*-
"""Chrome Web Store factory and review normalization."""

import hashlib
from typing import Any, Dict

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    CwsCsvStoreImplement,
    CwsExcelStoreImplement,
    CwsJsonStoreImplement,
    CwsJsonlStoreImplement,
)


class CwsStoreFactory:
    STORES = {
        "csv": CwsCsvStoreImplement,
        "json": CwsJsonStoreImplement,
        "jsonl": CwsJsonlStoreImplement,
        "excel": CwsExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = CwsStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[CwsStoreFactory.create_store] Invalid save option; cws supports csv, json, jsonl, excel"
            )
        return store_class()


def make_cws_review_id(extension_id: str, author: str, review_time: str, content: str) -> str:
    """Generate a deterministic review_id from extension + author + date + content."""
    raw = f"{extension_id}|{author.strip()}|{review_time.strip()}|{content.strip()[:120]}"
    return "cws_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


async def save_cws_review(review_item: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a Chrome Web Store review."""
    extension_id = str(review_item.get("extension_id") or "").strip()
    content = str(review_item.get("content") or "").strip()
    if not extension_id or not content:
        return {}

    review_id = str(review_item.get("review_id") or "").strip() or make_cws_review_id(
        extension_id,
        str(review_item.get("author") or ""),
        str(review_item.get("review_time") or ""),
        content,
    )

    save_item: Dict[str, Any] = {
        "review_id": review_id,
        "extension_id": extension_id,
        "extension_name": str(review_item.get("extension_name") or ""),
        "rating": int(review_item.get("rating") or 0),
        "content": content,
        "author": str(review_item.get("author") or ""),
        "review_time": str(review_item.get("review_time") or ""),
        "helpful_count": int(review_item.get("helpful_count") or 0),
        "ext_rating": float(review_item.get("ext_rating") or 0.0),
        "extension_url": str(
            review_item.get("extension_url")
            or f"https://chromewebstore.google.com/detail/{extension_id}/reviews"
        ),
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.cws] ext={save_item['extension_name'][:24]} ({save_item['rating']}★) "
        f"review={review_id}: {content[:36]}"
    )
    await CwsStoreFactory.create_store().store_content(save_item)
    return save_item
