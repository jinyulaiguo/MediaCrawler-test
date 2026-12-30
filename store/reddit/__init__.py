# -*- coding: utf-8 -*-
"""Reddit store factory and MVP noise-filtered post/comment normalization."""

from typing import Any, Dict, List

import config
from base.base_crawler import AbstractStore
from tools import utils
from var import source_keyword_var

from ._store_impl import (
    RedditCsvStoreImplement,
    RedditExcelStoreImplement,
    RedditJsonStoreImplement,
    RedditJsonlStoreImplement,
)

_INVALID_BODIES = {"", "[deleted]", "[removed]"}
_BOT_AUTHORS = {
    "automoderator",
    "trendingtattler",
    "remindmebot",
    "sneakpeekbot",
    "wikisummarizerbot",
}


class RedditStoreFactory:
    STORES = {
        "csv": RedditCsvStoreImplement,
        "json": RedditJsonStoreImplement,
        "jsonl": RedditJsonlStoreImplement,
        "excel": RedditExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = RedditStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[RedditStoreFactory.create_store] Invalid save option; reddit supports csv, json, jsonl, excel"
            )
        return store_class()


def should_drop_reddit_post(post_data: Dict[str, Any]) -> bool:
    """Filter out deleted posts or pure media/link posts with low discussion."""
    selftext = str(post_data.get("selftext") or "").strip()
    if selftext in ("[deleted]", "[removed]"):
        return True
    is_self = post_data.get("is_self", True)
    num_comments = int(post_data.get("num_comments") or 0)
    if is_self is False and not selftext and num_comments < 3:
        return True
    return False


def _is_noise_comment(comment_data: Dict[str, Any]) -> bool:
    author = str(comment_data.get("author") or "").strip()
    author_low = author.lower()
    if not author or author_low in _BOT_AUTHORS or author_low.endswith("bot"):
        return True
    body = str(comment_data.get("body") or "").strip()
    if body in _INVALID_BODIES or "i am a bot" in body.lower():
        return True
    return False


async def update_reddit_post(post_data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a Reddit post with MVP schema."""
    post_id = str(post_data.get("id") or "").strip()
    if not post_id or should_drop_reddit_post(post_data):
        return {}

    permalink = str(post_data.get("permalink") or "")
    post_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else (
        permalink or f"https://www.reddit.com/comments/{post_id}/"
    )

    save_item: Dict[str, Any] = {
        "post_id": post_id,
        "subreddit": str(post_data.get("subreddit") or ""),
        "link_flair_text": str(post_data.get("link_flair_text") or ""),
        "title": str(post_data.get("title") or ""),
        "selftext": str(post_data.get("selftext") or ""),
        "score": int(post_data.get("score") or 0),
        "upvote_ratio": float(post_data.get("upvote_ratio") or 0.0),
        "num_comments": int(post_data.get("num_comments") or 0),
        "created_utc": int(post_data.get("created_utc") or 0),
        "post_url": post_url,
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.reddit.update_reddit_post] reddit post {post_id}: {save_item.get('title')[:40]}"
    )
    await RedditStoreFactory.create_store().store_content(save_item)
    return save_item


def _collect_mvp_comments(
    children: List[Dict[str, Any]],
    *,
    post_id: str,
    parent_comment_id: str = "",
    depth: int = 0,
    enable_sub_comments: bool = False,
) -> List[Dict[str, Any]]:
    """Collect depth 0 and high-score (score >= 2) depth 1 comments, dropping bots & deleted."""
    if depth > 1:
        return []
    result: List[Dict[str, Any]] = []
    for child in children:
        if not isinstance(child, dict) or child.get("kind") != "t1":
            continue
        c = child.get("data") or {}
        cid = str(c.get("id") or "").strip()
        if not cid or _is_noise_comment(c):
            continue
        score = int(c.get("score") or 0)
        if depth == 1 and score < 2:
            continue

        result.append(
            {
                "comment_id": cid,
                "post_id": post_id,
                "parent_comment_id": parent_comment_id,
                "depth": depth,
                "is_submitter": bool(c.get("is_submitter")),
                "content": str(c.get("body") or "").strip(),
                "score": score,
                "created_utc": int(c.get("created_utc") or 0),
                "last_modify_ts": utils.get_current_timestamp(),
                "source_keyword": source_keyword_var.get(),
            }
        )
        if depth == 0 and enable_sub_comments:
            replies = c.get("replies")
            if isinstance(replies, dict):
                sub_children = ((replies.get("data") or {}).get("children") or [])
                result.extend(
                    _collect_mvp_comments(
                        sub_children,
                        post_id=post_id,
                        parent_comment_id=cid,
                        depth=1,
                        enable_sub_comments=True,
                    )
                )
    return result


async def batch_update_reddit_comments(
    post_id: str,
    comment_children: List[Dict[str, Any]],
    *,
    enable_sub_comments: bool = False,
    max_comments: int = 10,
) -> int:
    """Persist top-N filtered comments (depth 0 + high-score depth 1) for `post_id`."""
    collected = _collect_mvp_comments(
        comment_children,
        post_id=post_id,
        depth=0,
        enable_sub_comments=enable_sub_comments,
    )
    if not collected:
        return 0
    collected.sort(key=lambda item: item["score"], reverse=True)
    selected = collected[:max_comments] if max_comments > 0 else collected
    store = RedditStoreFactory.create_store()
    for item in selected:
        await store.store_comment(item)
    return len(selected)
