# -*- coding: utf-8 -*-
"""Reddit stateless ingest adapter and risk probe for ego-lite."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import config
from store import reddit as reddit_store
from var import crawler_type_var, source_keyword_var

_RISK_TEXT_MARKERS = (
    "whoa there, pardner",
    "you have been blocked",
    "too many requests",
    "please verify you are a human",
    "rate limit",
)


@dataclass
class RedditIngestResult:
    status: str  # "ok" | "risk_blocked" | "login_required" | "empty" | "error"
    posts_saved: int = 0
    comments_saved: int = 0
    post_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_reddit_risk(payload: Union[Dict[str, Any], List[Any], str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect Reddit rate-limit / block / error signals."""
    if isinstance(payload, str):
        low = payload.lower()
        for marker in _RISK_TEXT_MARKERS:
            if marker in low:
                return True, "DOM_RISK_MARKER", f"页面包含风控提示: {marker}"
        return False, None, None

    if isinstance(payload, dict):
        if payload.get("loginRequired"):
            return True, "LOGIN_REQUIRED", "检测到 Reddit 未登录或登录失效"
        if payload.get("httpStatus") in (403, 429):
            return True, f"HTTP_{payload['httpStatus']}", f"Reddit 接口限流或拦截 ({payload['httpStatus']})"
        if payload.get("error") in (403, 429):
            return True, f"API_{payload['error']}", str(payload.get("message") or "Reddit API error")

    return False, None, None


@contextmanager
def _scoped_ingest_context(
    *,
    source_keyword: Optional[str],
    save_option: Optional[str],
    enable_comments: Optional[bool],
    enable_sub_comments: Optional[bool],
):
    prev_save = config.SAVE_DATA_OPTION
    prev_comments = config.ENABLE_GET_COMMENTS
    prev_sub = config.ENABLE_GET_SUB_COMMENTS
    if save_option is not None:
        config.SAVE_DATA_OPTION = save_option
    if enable_comments is not None:
        config.ENABLE_GET_COMMENTS = enable_comments
    if enable_sub_comments is not None:
        config.ENABLE_GET_SUB_COMMENTS = enable_sub_comments

    tok_type = crawler_type_var.set("search")
    tok_kw = source_keyword_var.set(source_keyword or "")
    try:
        yield
    finally:
        crawler_type_var.reset(tok_type)
        source_keyword_var.reset(tok_kw)
        config.SAVE_DATA_OPTION = prev_save
        config.ENABLE_GET_COMMENTS = prev_comments
        config.ENABLE_GET_SUB_COMMENTS = prev_sub


async def ingest_reddit_payload(
    payload: Union[List[Any], Dict[str, Any]],
    *,
    source_keyword: Optional[str] = None,
    save_option: Optional[str] = None,
    enable_comments: bool = True,
    enable_sub_comments: bool = False,
    persist: bool = True,
) -> RedditIngestResult:
    """Ingest a Reddit post+comments `.json` listing payload."""
    risk, code, reason = detect_reddit_risk(payload)
    if risk:
        return RedditIngestResult(
            status="login_required" if code == "LOGIN_REQUIRED" else "risk_blocked",
            risk_detected=True,
            risk_code=code,
            risk_reason=reason,
        )

    listings = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(listings, list) or not listings:
        return RedditIngestResult(status="empty")

    post_children = (((listings[0] or {}).get("data") or {}).get("children") or [])
    if not post_children:
        return RedditIngestResult(status="empty")

    post_data = (post_children[0] or {}).get("data") or {}
    post_id = str(post_data.get("id") or "").strip()
    if not post_id:
        return RedditIngestResult(status="empty")

    comment_children = []
    if len(listings) > 1 and isinstance(listings[1], dict):
        comment_children = ((listings[1].get("data") or {}).get("children") or [])

    posts_saved = 0
    comments_saved = 0

    with _scoped_ingest_context(
        source_keyword=source_keyword,
        save_option=save_option,
        enable_comments=enable_comments,
        enable_sub_comments=enable_sub_comments,
    ):
        if persist:
            saved_post = await reddit_store.update_reddit_post(post_data)
            if not saved_post:
                return RedditIngestResult(status="filtered", post_ids=[post_id])
            posts_saved = 1
            if enable_comments and comment_children:
                comments_saved = await reddit_store.batch_update_reddit_comments(
                    post_id,
                    comment_children,
                    enable_sub_comments=enable_sub_comments,
                    max_comments=10,
                )

    return RedditIngestResult(
        status="ok",
        posts_saved=posts_saved,
        comments_saved=comments_saved,
        post_ids=[post_id],
    )
