# -*- coding: utf-8 -*-
"""无状态小红书（XHS）混合采集解析接入层。

面向 ego-lite 等浏览器 Agent 抓取的原始 HTML / XHR JSON 载荷，
提供风控信号探测、载荷规范化提取以及复用现有 store/xhs 的落盘能力。
"""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

import humps

import config
from media_platform.xhs import media as xhs_media
from media_platform.xhs.extractor import XiaoHongShuExtractor
from store import xhs as xhs_store
from tools import utils
from var import crawler_type_var, source_keyword_var

PayloadType = Literal[
    "auto",
    "note_html",
    "feed_json",
    "search_json",
    "comment_json",
    "sub_comment_json",
]

_RISK_HTML_MARKERS = (
    "安全限制",
    "访问频次",
    "滑动验证",
    "验证码",
    "captcha",
)

_RISK_ERROR_CODES = {401, 403, 429, 461, 471, 300011, 300012, -1}

# 保护对全局 config.SAVE_DATA_OPTION 的临时切换，避免并发请求互相覆盖
_STORE_CONFIG_LOCK = asyncio.Lock()


@dataclass
class XhsIngestResult:
    """XHS 载荷解析与入库结果。"""

    status: Literal["ok", "risk_blocked", "empty", "error"]
    payload_type: str
    notes_saved: int = 0
    comments_saved: int = 0
    note_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None
    notes: List[Dict[str, Any]] = field(default_factory=list)
    comments: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _extract_initial_state_dict(html: str) -> Optional[Dict[str, Any]]:
    """从详情页 HTML 中提取 window.__INITIAL_STATE__ 并转为 snake_case 字典。"""
    matches = re.findall(r"window\.__INITIAL_STATE__=(\{.*\})</script>", html)
    if not matches:
        return None
    raw_state = matches[0].replace("undefined", '""')
    if raw_state == "{}":
        return {}
    return humps.decamelize(json.loads(raw_state))


def detect_xhs_risk(
    raw_payload: Union[str, Dict[str, Any]],
) -> Tuple[bool, Optional[str], Optional[str]]:
    """检测原始 HTML 或 JSON 载荷中的小红书风控/拦截信号。"""
    if isinstance(raw_payload, dict):
        code = raw_payload.get("code")
        success = raw_payload.get("success")
        msg = raw_payload.get("msg") or raw_payload.get("message")

        if success is False or (code is not None and code != 0):
            code_str = str(code) if code is not None else "API_FAILURE"
            is_known_risk = code in _RISK_ERROR_CODES
            reason = msg or ("触发平台风控/验证限制" if is_known_risk else "接口返回非零错误码")
            return True, code_str, str(reason)
        return False, None, None

    html_lower = raw_payload.lower()
    if "window.__initial_state__" not in html_lower or "notedetailmap" not in html_lower:
        for marker in _RISK_HTML_MARKERS:
            if marker in html_lower:
                return True, "HTML_CAPTCHA_OR_RISK", f"页面命中风控关键词: {marker}"
        return True, "HTML_MISSING_STATE", "页面缺少 noteDetailMap（可能触发验证码、未登录或笔记不存在）"

    return False, None, None


def _unwrap_data(raw_json: Dict[str, Any]) -> Dict[str, Any]:
    """兼容完整响应体（含 data 包装）与已解包响应体。"""
    inner = raw_json.get("data")
    if isinstance(inner, dict):
        return inner
    return raw_json


def _detect_json_type(data: Dict[str, Any]) -> PayloadType:
    """根据解包后的 JSON 结构自动推断载荷类型。"""
    if "comments" in data and isinstance(data["comments"], list):
        comments = data["comments"]
        if any(
            isinstance(c, dict) and (c.get("target_comment") or c.get("targetComment"))
            for c in comments
        ):
            return "sub_comment_json"
        return "comment_json"

    if "items" in data and isinstance(data["items"], list):
        for item in data["items"]:
            if not isinstance(item, dict):
                continue
            if item.get("model_type") in ("rec_query", "hot_query"):
                continue
            if "model_type" in item or "modelType" in item:
                return "search_json"
            note_card = item.get("note_card") or item.get("noteCard")
            if isinstance(note_card, dict):
                if ("display_title" in note_card or "displayTitle" in note_card) and not (
                    "desc" in note_card or "tag_list" in note_card or "tagList" in note_card
                ):
                    return "search_json"
                return "feed_json"
        return "feed_json"

    return "feed_json"


def _normalize_note_card(
    item: Dict[str, Any],
    default_xsec_token: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """将 feed_json 或 search_json 单条项规范化为 update_xhs_note 兼容的字典。"""
    raw_item = humps.decamelize(item)
    if raw_item.get("model_type") in ("rec_query", "hot_query"):
        return None

    note_card = raw_item.get("note_card")
    note_dict = dict(note_card) if isinstance(note_card, dict) else dict(raw_item)

    resolved_note_id = (
        note_dict.get("note_id")
        or raw_item.get("id")
        or raw_item.get("note_id")
    )
    if not resolved_note_id:
        return None

    note_dict["note_id"] = resolved_note_id
    if not note_dict.get("title") and note_dict.get("display_title"):
        note_dict["title"] = note_dict["display_title"]

    resolved_token = (
        note_dict.get("xsec_token")
        or raw_item.get("xsec_token")
        or default_xsec_token
        or ""
    )
    note_dict["xsec_token"] = resolved_token
    return note_dict


def _extract_notes_from_html(
    html: str,
    note_id: Optional[str],
    default_xsec_token: Optional[str],
) -> List[Dict[str, Any]]:
    """从详情页 HTML 中提取笔记字典（支持自动识别首个 note_id）。"""
    state = _extract_initial_state_dict(html)
    if not state:
        return []

    detail_map = state.get("note", {}).get("note_detail_map", {})
    if not isinstance(detail_map, dict) or not detail_map:
        return []

    target_id = note_id
    if not target_id:
        # 自动挑选第一个包含有效 note 对象的 key
        for key, val in detail_map.items():
            if isinstance(val, dict) and isinstance(val.get("note"), dict) and val["note"]:
                target_id = key
                break
    if not target_id:
        return []

    extractor = XiaoHongShuExtractor()
    note_detail = extractor.extract_note_detail_from_html(target_id, html)
    if not note_detail:
        return []

    note_detail["note_id"] = note_detail.get("note_id") or target_id
    if default_xsec_token and not note_detail.get("xsec_token"):
        note_detail["xsec_token"] = default_xsec_token
    return [note_detail]


@asynccontextmanager
async def _scoped_store_context(source_keyword: str, save_option: Optional[str]):
    """安全注入关键词、任务类型上下文与存储格式配置，退出时自动还原。"""
    kw_token = source_keyword_var.set(source_keyword)
    ct_token = (
        crawler_type_var.set("search" if source_keyword else "detail")
        if not crawler_type_var.get()
        else None
    )
    if not save_option:
        try:
            yield
        finally:
            if ct_token is not None:
                crawler_type_var.reset(ct_token)
            source_keyword_var.reset(kw_token)
        return

    async with _STORE_CONFIG_LOCK:
        prev_save_option = config.SAVE_DATA_OPTION
        config.SAVE_DATA_OPTION = save_option
        try:
            yield
        finally:
            config.SAVE_DATA_OPTION = prev_save_option
            if ct_token is not None:
                crawler_type_var.reset(ct_token)
            source_keyword_var.reset(kw_token)


async def _download_note_media_if_enabled(note_detail: Dict[str, Any], enable_media: bool) -> None:
    """仅在显式开启 enable_media 时下载笔记关联媒体。"""
    if not enable_media:
        return
    try:
        from media_downloader import MediaDownloader

        items = xhs_media.build_media_items(note_detail)
        if items:
            downloader = MediaDownloader(
                platform="xhs",
                save_dir=config.SAVE_MEDIA_DIR if hasattr(config, "SAVE_MEDIA_DIR") else "data",
            )
            await downloader.download_all(items)
    except Exception as exc:
        utils.logger.error(f"[xhs.ingest] 媒体下载异常: {exc}")


async def ingest_xhs_payload(
    payload: Union[str, Dict[str, Any]],
    *,
    payload_type: PayloadType = "auto",
    note_id: Optional[str] = None,
    xsec_token: Optional[str] = None,
    source_keyword: str = "",
    save_option: Optional[str] = None,
    enable_comments: bool = True,
    enable_sub_comments: bool = True,
    enable_media: bool = False,
    persist: bool = True,
) -> XhsIngestResult:
    """解析 ego-lite 捕获的 XHS HTML 或 XHR JSON 载荷并按配置落盘。"""
    parsed_payload: Union[str, Dict[str, Any]] = payload
    if isinstance(payload, str):
        stripped = payload.strip()
        if not stripped:
            return XhsIngestResult(status="empty", payload_type=payload_type)
        if stripped.startswith("{"):
            try:
                parsed_payload = json.loads(stripped)
            except json.JSONDecodeError:
                parsed_payload = payload

    risk_detected, risk_code, risk_reason = detect_xhs_risk(parsed_payload)
    resolved_type: str = payload_type
    if resolved_type == "auto":
        if isinstance(parsed_payload, str):
            resolved_type = "note_html"
        else:
            resolved_type = _detect_json_type(_unwrap_data(parsed_payload))

    if risk_detected:
        return XhsIngestResult(
            status="risk_blocked",
            payload_type=resolved_type,
            risk_detected=True,
            risk_code=risk_code,
            risk_reason=risk_reason,
        )

    notes: List[Dict[str, Any]] = []
    comments: List[Dict[str, Any]] = []

    if resolved_type == "note_html":
        if not isinstance(parsed_payload, str):
            return XhsIngestResult(
                status="error",
                payload_type=resolved_type,
                risk_reason="note_html 模式需要字符串 HTML 载荷",
            )
        notes = _extract_notes_from_html(parsed_payload, note_id=note_id, default_xsec_token=xsec_token)
    elif resolved_type in ("feed_json", "search_json"):
        if not isinstance(parsed_payload, dict):
            return XhsIngestResult(
                status="error",
                payload_type=resolved_type,
                risk_reason=f"{resolved_type} 模式需要 JSON 对象载荷",
            )
        data = _unwrap_data(parsed_payload)
        for item in data.get("items", []) or []:
            if isinstance(item, dict):
                normalized = _normalize_note_card(item, default_xsec_token=xsec_token)
                if normalized:
                    notes.append(normalized)
    elif resolved_type in ("comment_json", "sub_comment_json"):
        if not isinstance(parsed_payload, dict):
            return XhsIngestResult(
                status="error",
                payload_type=resolved_type,
                risk_reason=f"{resolved_type} 模式需要 JSON 对象载荷",
            )
        data = _unwrap_data(parsed_payload)
        raw_comments = data.get("comments", []) or []
        comments = [humps.decamelize(c) for c in raw_comments if isinstance(c, dict)]

    notes_saved = 0
    comments_saved = 0
    note_ids: List[str] = []

    if persist:
        async with _scoped_store_context(source_keyword=source_keyword, save_option=save_option):
            for note_item in notes:
                await xhs_store.update_xhs_note(note_item)
                await _download_note_media_if_enabled(note_item, enable_media=enable_media)
                notes_saved += 1
                if note_item.get("note_id"):
                    note_ids.append(str(note_item["note_id"]))

            should_save_comments = (
                enable_comments
                if resolved_type == "comment_json"
                else enable_comments and enable_sub_comments
            )
            if comments and should_save_comments:
                # 若未显式传入 note_id，尝试从评论载荷自身提取
                resolved_comment_note_id = note_id or next(
                    (
                        str(c.get("note_id"))
                        for c in comments
                        if c.get("note_id")
                    ),
                    "",
                )
                await xhs_store.batch_update_xhs_note_comments(
                    resolved_comment_note_id, comments
                )
                comments_saved = len(comments)
                if resolved_comment_note_id and resolved_comment_note_id not in note_ids:
                    note_ids.append(resolved_comment_note_id)
    else:
        note_ids = [str(n["note_id"]) for n in notes if n.get("note_id")]

    status: Literal["ok", "empty"] = "ok" if (notes or comments) else "empty"
    return XhsIngestResult(
        status=status,
        payload_type=resolved_type,
        notes_saved=notes_saved,
        comments_saved=comments_saved,
        note_ids=note_ids,
        notes=notes,
        comments=comments,
    )
