# -*- coding: utf-8 -*-
"""X (Twitter) store factory and tweet/reply normalization helpers."""

from typing import Any, Dict, List

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    XCsvStoreImplement,
    XExcelStoreImplement,
    XJsonStoreImplement,
    XJsonlStoreImplement,
)


class XStoreFactory:
    STORES = {
        "csv": XCsvStoreImplement,
        "json": XJsonStoreImplement,
        "jsonl": XJsonlStoreImplement,
        "excel": XExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = XStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[XStoreFactory.create_store] Invalid save option; x supports csv, json, jsonl, excel"
            )
        return store_class()


async def update_x_tweet(tweet: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a main X tweet."""
    tweet_id = str(tweet.get("tweet_id") or "").strip()
    if not tweet_id:
        return {}

    images = tweet.get("images") or []
    save_item: Dict[str, Any] = {
        "tweet_id": tweet_id,
        "author_name": str(tweet.get("author_name") or ""),
        "author_handle": str(tweet.get("author_handle") or ""),
        "text": str(tweet.get("text") or ""),
        "publish_time": str(tweet.get("publish_time") or ""),
        "reply_count": int(tweet.get("reply_count") or 0),
        "repost_count": int(tweet.get("repost_count") or 0),
        "like_count": int(tweet.get("like_count") or 0),
        "views_text": str(tweet.get("views_text") or ""),
        "image_list": ",".join(str(u) for u in images if u),
        "tweet_url": str(tweet.get("tweet_url") or f"https://x.com/i/web/status/{tweet_id}"),
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.x.update_x_tweet] x tweet {tweet_id}: {save_item.get('text')[:40]}"
    )
    await XStoreFactory.create_store().store_content(save_item)
    return save_item


async def batch_update_x_replies(tweet_id: str, replies: List[Dict[str, Any]]) -> int:
    """Persist reply comments belonging to `tweet_id`."""
    if not replies:
        return 0
    store = XStoreFactory.create_store()
    saved = 0
    for r in replies:
        comment_id = str(r.get("comment_id") or r.get("tweet_id") or "").strip()
        if not comment_id or comment_id == tweet_id:
            continue
        save_comment: Dict[str, Any] = {
            "comment_id": comment_id,
            "tweet_id": tweet_id,
            "author_name": str(r.get("author_name") or ""),
            "author_handle": str(r.get("author_handle") or ""),
            "content": str(r.get("text") or r.get("content") or ""),
            "publish_time": str(r.get("publish_time") or ""),
            "reply_count": int(r.get("reply_count") or 0),
            "repost_count": int(r.get("repost_count") or 0),
            "like_count": int(r.get("like_count") or 0),
            "comment_url": str(r.get("tweet_url") or f"https://x.com/i/web/status/{comment_id}"),
            "last_modify_ts": utils.get_current_timestamp(),
            "source_keyword": source_keyword_var.get(),
        }
        await store.store_comment(save_comment)
        saved += 1
    return saved
