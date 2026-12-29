# -*- coding: utf-8 -*-
"""Douyin stateless ingest adapter and risk probe for ego-lite hybrid collection."""

import json
import re
import urllib.parse
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import config
from store import douyin as douyin_store
from var import crawler_type_var, source_keyword_var

_RISK_TEXT_MARKERS = (
    "滑动验证",
    "安全验证",
    "请完成验证",
    "验证码",
    "访问过于频繁",
)


@dataclass
class DouyinIngestResult:
    status: str  # "ok" | "risk_blocked" | "empty" | "error"
    payload_type: str = "unknown"
    awemes_saved: int = 0
    comments_saved: int = 0
    aweme_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_douyin_risk(payload: Union[Dict[str, Any], str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect captcha / rate-limit / login risk signals from Douyin JSON or HTML."""
    if isinstance(payload, str):
        for marker in _RISK_TEXT_MARKERS:
            if marker in payload:
                return True, "DOM_RISK_MARKER", f"页面包含风控提示: {marker}"
        return False, None, None

    if isinstance(payload, dict):
        if payload.get("verify_check") or payload.get("captcha"):
            return True, "API_CAPTCHA", "接口返回验证码校验字段"
        status_code = payload.get("status_code")
        status_msg = str(payload.get("status_msg") or "")
        if status_code not in (None, 0):
            if any(k in status_msg for k in ("验证", "频繁", "限制", "风控")):
                return True, f"STATUS_{status_code}", f"接口风控异常 ({status_code}): {status_msg}"
        if any(k in status_msg for k in _RISK_TEXT_MARKERS):
            return True, f"STATUS_{status_code or 'MSG'}", f"接口风控提示: {status_msg}"

    return False, None, None


@contextmanager
def _scoped_ingest_context(
    *,
    source_keyword: Optional[str],
    save_option: Optional[str],
    enable_comments: Optional[bool],
    enable_sub_comments: Optional[bool],
    enable_media: Optional[bool],
):
    prev_save = config.SAVE_DATA_OPTION
    prev_comments = config.ENABLE_GET_COMMENTS
    prev_sub = config.ENABLE_GET_SUB_COMMENTS
    prev_media = config.ENABLE_GET_MEDIA

    if save_option is not None:
        config.SAVE_DATA_OPTION = save_option
    if enable_comments is not None:
        config.ENABLE_GET_COMMENTS = enable_comments
    if enable_sub_comments is not None:
        config.ENABLE_GET_SUB_COMMENTS = enable_sub_comments
    if enable_media is not None:
        config.ENABLE_GET_MEDIA = enable_media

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
        config.ENABLE_GET_MEDIA = prev_media


def _extract_render_data_from_html(html: str) -> Optional[Dict[str, Any]]:
    match = re.search(r'<script id="RENDER_DATA"[^>]*>([^<]+)</script>', html)
    if not match:
        return None
    try:
        decoded = urllib.parse.unquote(match.group(1))
        data = json.loads(decoded)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _find_aweme_dicts(obj: Any) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    if isinstance(obj, dict):
        if obj.get("aweme_id") and isinstance(obj.get("desc"), str):
            found.append(obj)
            return found
        for val in obj.values():
            found.extend(_find_aweme_dicts(val))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_aweme_dicts(item))
    return found


async def ingest_douyin_payload(
    payload: Union[Dict[str, Any], str],
    *,
    aweme_id: Optional[str] = None,
    source_keyword: Optional[str] = None,
    save_option: Optional[str] = None,
    enable_comments: Optional[bool] = None,
    enable_sub_comments: Optional[bool] = None,
    enable_media: Optional[bool] = None,
    persist: bool = True,
) -> DouyinIngestResult:
    """Parse and persist Douyin search/detail/comment JSON or SSR HTML payload."""
    is_risk, risk_code, risk_reason = detect_douyin_risk(payload)
    if is_risk:
        return DouyinIngestResult(
            status="risk_blocked",
            risk_detected=True,
            risk_code=risk_code,
            risk_reason=risk_reason,
        )

    awemes_to_save: List[Dict[str, Any]] = []
    comments_to_save: List[Dict[str, Any]] = []
    payload_type = "unknown"

    if isinstance(payload, str):
        payload_type = "aweme_html"
        render_data = _extract_render_data_from_html(payload)
        if render_data:
            awemes_to_save.extend(_find_aweme_dicts(render_data))
    elif isinstance(payload, dict):
        if isinstance(payload.get("aweme_detail"), dict):
            payload_type = "detail_json"
            awemes_to_save.append(payload["aweme_detail"])
        elif isinstance(payload.get("data"), list):
            payload_type = "search_json"
            for entry in payload["data"]:
                if not isinstance(entry, dict):
                    continue
                aweme_info = entry.get("aweme_info")
                if isinstance(aweme_info, dict) and aweme_info.get("aweme_id"):
                    awemes_to_save.append(aweme_info)
                elif entry.get("aweme_id"):
                    awemes_to_save.append(entry)
        elif isinstance(payload.get("comments"), list):
            raw_comments = [c for c in payload["comments"] if isinstance(c, dict)]
            is_sub = any(str(c.get("reply_id", "0")) not in ("", "0", "None") for c in raw_comments)
            payload_type = "sub_comment_json" if is_sub else "comment_json"
            comments_to_save.extend(raw_comments)

    if not awemes_to_save and not comments_to_save:
        return DouyinIngestResult(status="empty", payload_type=payload_type)

    saved_ids: List[str] = []
    comments_saved = 0

    with _scoped_ingest_context(
        source_keyword=source_keyword,
        save_option=save_option,
        enable_comments=enable_comments,
        enable_sub_comments=enable_sub_comments,
        enable_media=enable_media,
    ):
        for item in awemes_to_save:
            aid = str(item.get("aweme_id") or "").strip()
            if not aid:
                continue
            if persist:
                await douyin_store.update_douyin_aweme(item)
            if aid not in saved_ids:
                saved_ids.append(aid)

        allow_comments = config.ENABLE_GET_COMMENTS if payload_type != "sub_comment_json" else (
            config.ENABLE_GET_COMMENTS and config.ENABLE_GET_SUB_COMMENTS
        )
        if comments_to_save and allow_comments:
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            for c in comments_to_save:
                cid_aid = str(c.get("aweme_id") or aweme_id or "").strip()
                if not cid_aid:
                    continue
                c.setdefault("aweme_id", cid_aid)
                grouped.setdefault(cid_aid, []).append(c)
            for target_aid, batch in grouped.items():
                if persist:
                    await douyin_store.batch_update_dy_aweme_comments(target_aid, batch)
                comments_saved += len(batch)

    return DouyinIngestResult(
        status="ok",
        payload_type=payload_type,
        awemes_saved=len(saved_ids),
        comments_saved=comments_saved,
        aweme_ids=saved_ids,
    )
