# -*- coding: utf-8 -*-
"""X (Twitter) stateless ingest adapter and risk probe for ego-lite."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import config
from store import x as x_store
from var import crawler_type_var, source_keyword_var

_RISK_TEXT_MARKERS = (
    "Rate limit exceeded",
    "Verify your identity",
    "Something went wrong. Try reloading",
    "Account suspended",
    "Are you a robot",
    "Unusual login activity",
)


@dataclass
class XIngestResult:
    status: str  # "ok" | "risk_blocked" | "login_required" | "empty" | "error"
    tweets_saved: int = 0
    replies_saved: int = 0
    tweet_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_x_risk(payload: Union[Dict[str, Any], str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect X rate-limit / captcha / login-required signals."""
    if isinstance(payload, str):
        for marker in _RISK_TEXT_MARKERS:
            if marker.lower() in payload.lower():
                return True, "DOM_RISK_MARKER", f"页面包含风控提示: {marker}"
        return False, None, None

    if isinstance(payload, dict):
        if payload.get("loginRequired"):
            return True, "LOGIN_REQUIRED", "检测到 X 未登录或跳转登录页"
        hit_risk = payload.get("hitRisk")
        if hit_risk:
            return True, "DOM_RISK_MARKER", f"页面触发风控: {hit_risk}"

    return False, None, None


@contextmanager
def _scoped_ingest_context(
    *,
    source_keyword: Optional[str],
    save_option: Optional[str],
    enable_comments: Optional[bool],
):
    prev_save = config.SAVE_DATA_OPTION
    prev_comments = config.ENABLE_GET_COMMENTS
    if save_option is not None:
        config.SAVE_DATA_OPTION = save_option
    if enable_comments is not None:
        config.ENABLE_GET_COMMENTS = enable_comments

    tok_type = crawler_type_var.set("search")
    tok_kw = source_keyword_var.set(source_keyword or "")
    try:
        yield
    finally:
        crawler_type_var.reset(tok_type)
        source_keyword_var.reset(tok_kw)
        config.SAVE_DATA_OPTION = prev_save
        config.ENABLE_GET_COMMENTS = prev_comments


async def ingest_x_payload(
    payload: Dict[str, Any],
    *,
    source_keyword: Optional[str] = None,
    save_option: Optional[str] = None,
    enable_comments: bool = True,
    persist: bool = True,
) -> XIngestResult:
    """Ingest extracted X tweet detail + replies payload."""
    if not isinstance(payload, dict):
        return XIngestResult(status="error", risk_reason="Unsupported payload type")

    risk, code, reason = detect_x_risk(payload)
    if risk:
        return XIngestResult(
            status="login_required" if code == "LOGIN_REQUIRED" else "risk_blocked",
            risk_detected=True,
            risk_code=code,
            risk_reason=reason,
        )

    main_tweet = payload.get("tweet")
    replies = payload.get("replies") or []
    if not isinstance(main_tweet, dict) or not main_tweet.get("tweet_id"):
        return XIngestResult(status="empty")

    tweet_id = str(main_tweet["tweet_id"]).strip()
    tweets_saved = 0
    replies_saved = 0

    with _scoped_ingest_context(
        source_keyword=source_keyword,
        save_option=save_option,
        enable_comments=enable_comments,
    ):
        if persist:
            await x_store.update_x_tweet(main_tweet)
            tweets_saved = 1
            if enable_comments and isinstance(replies, list) and replies:
                replies_saved = await x_store.batch_update_x_replies(tweet_id, replies)

    return XIngestResult(
        status="ok",
        tweets_saved=tweets_saved,
        replies_saved=replies_saved,
        tweet_ids=[tweet_id],
    )
