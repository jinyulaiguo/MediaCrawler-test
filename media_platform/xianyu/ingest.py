# -*- coding: utf-8 -*-
"""Xianyu (Goofish) stateless ingest adapter and risk probe for ego-lite."""

import json
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import config
from store import xianyu as xianyu_store
from var import crawler_type_var, source_keyword_var

_RISK_TEXT_MARKERS = (
    "滑动验证",
    "安全验证",
    "请完成验证",
    "验证码",
    "访问过于频繁",
    "RGV587",
    "FAIL_SYS_USER_VALIDATE",
)


@dataclass
class XianyuIngestResult:
    status: str  # "ok" | "risk_blocked" | "login_required" | "empty" | "error"
    payload_type: str = "unknown"
    items_saved: int = 0
    item_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_xianyu_risk(payload: Union[Dict[str, Any], str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect captcha / rate-limit / session-expired signals from Xianyu JSON or HTML."""
    if isinstance(payload, str):
        for marker in _RISK_TEXT_MARKERS:
            if marker in payload:
                return True, "DOM_RISK_MARKER", f"页面包含风控提示: {marker}"
        return False, None, None

    if isinstance(payload, dict):
        ret_list = payload.get("ret")
        ret_str = " ".join(str(x) for x in ret_list) if isinstance(ret_list, list) else str(ret_list or "")
        if "FAIL_SYS_SESSION_EXPIRED" in ret_str or "FAIL_SYS_ILEGEL_SIGN" in ret_str:
            return True, "SESSION_EXPIRED", f"接口会话失效或需要重新登录: {ret_str}"
        if any(k in ret_str for k in ("RGV587", "FAIL_SYS_USER_VALIDATE", "FAIL_SYS_TRAFFIC_LIMIT")):
            return True, "MTOP_RISK", f"接口触发风控校验: {ret_str}"
        for marker in _RISK_TEXT_MARKERS:
            if marker in ret_str:
                return True, "MTOP_RISK_MARKER", f"接口返回风控提示: {ret_str}"

    return False, None, None


@contextmanager
def _scoped_ingest_context(
    *,
    source_keyword: Optional[str],
    save_option: Optional[str],
):
    prev_save = config.SAVE_DATA_OPTION
    if save_option is not None:
        config.SAVE_DATA_OPTION = save_option

    tok_type = crawler_type_var.set("search")
    tok_kw = source_keyword_var.set(source_keyword or "")
    try:
        yield
    finally:
        crawler_type_var.reset(tok_type)
        source_keyword_var.reset(tok_kw)
        config.SAVE_DATA_OPTION = prev_save


async def ingest_xianyu_payload(
    payload: Union[Dict[str, Any], str],
    *,
    source_keyword: Optional[str] = None,
    save_option: Optional[str] = None,
    persist: bool = True,
) -> XianyuIngestResult:
    """Ingest a single Xianyu mtop JSON payload (detail or search)."""
    if isinstance(payload, str):
        risk, code, reason = detect_xianyu_risk(payload)
        if risk:
            return XianyuIngestResult(
                status="risk_blocked",
                payload_type="html_or_text",
                risk_detected=True,
                risk_code=code,
                risk_reason=reason,
            )
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            return XianyuIngestResult(status="error", risk_reason=f"Invalid JSON payload: {exc}")

    if not isinstance(payload, dict):
        return XianyuIngestResult(status="error", risk_reason="Unsupported payload type")

    risk, code, reason = detect_xianyu_risk(payload)
    if risk:
        return XianyuIngestResult(
            status="login_required" if code == "SESSION_EXPIRED" else "risk_blocked",
            payload_type="mtop_error",
            risk_detected=True,
            risk_code=code,
            risk_reason=reason,
        )

    data = payload.get("data") or {}
    with _scoped_ingest_context(source_keyword=source_keyword, save_option=save_option):
        # 1. Detail API: mtop.taobao.idle.pc.detail
        if isinstance(data, dict) and isinstance(data.get("itemDO"), dict):
            item_id = str(data["itemDO"].get("itemId") or "").strip()
            if not item_id:
                return XianyuIngestResult(status="empty", payload_type="detail")
            if persist:
                await xianyu_store.update_xianyu_item_from_detail(data)
            return XianyuIngestResult(
                status="ok",
                payload_type="detail",
                items_saved=1 if persist else 0,
                item_ids=[item_id],
            )

        # 2. Search API: mtop.taobao.idlemtopsearch.pc.search
        result_list = data.get("resultList") if isinstance(data, dict) else None
        if isinstance(result_list, list):
            saved = 0
            item_ids: List[str] = []
            for entry in result_list:
                if not isinstance(entry, dict):
                    continue
                main = ((entry.get("data") or {}).get("item") or {}).get("main") or {}
                ex = main.get("exContent") or {}
                detail_params = ex.get("detailParams") or {}
                args = (main.get("clickParam") or {}).get("args") or {}
                iid = str(detail_params.get("itemId") or args.get("item_id") or args.get("id") or "").strip()
                if not iid:
                    continue
                item_ids.append(iid)
                if persist:
                    await xianyu_store.update_xianyu_item_from_search(entry)
                    saved += 1
            return XianyuIngestResult(
                status="ok" if item_ids else "empty",
                payload_type="search",
                items_saved=saved,
                item_ids=item_ids,
            )

    return XianyuIngestResult(status="empty", payload_type="unknown")
