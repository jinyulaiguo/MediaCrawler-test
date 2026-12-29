# -*- coding: utf-8 -*-
"""Boss Zhipin stateless ingest adapter and risk probe for ego-lite."""

import json
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

import config
from store import boss as boss_store
from var import crawler_type_var, source_keyword_var

_RISK_TEXT_MARKERS = (
    "请完成安全验证",
    "滑动验证",
    "行为验证",
    "异常访问",
    "访问过于频繁",
    "请拖动滑块",
)


@dataclass
class BossIngestResult:
    status: str  # "ok" | "risk_blocked" | "login_required" | "empty" | "error"
    payload_type: str = "unknown"
    jobs_saved: int = 0
    job_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_boss_risk(payload: Union[Dict[str, Any], str]) -> Tuple[bool, Optional[str], Optional[str]]:
    """Detect captcha / rate-limit / login signals from Boss Zhipin JSON or HTML."""
    if isinstance(payload, str):
        for marker in _RISK_TEXT_MARKERS:
            if marker in payload:
                return True, "DOM_RISK_MARKER", f"页面包含风控提示: {marker}"
        return False, None, None

    if isinstance(payload, dict):
        code = payload.get("code")
        msg = str(payload.get("message") or "")
        if code not in (None, 0):
            if code in (36, 401) or "登录" in msg:
                return True, f"CODE_{code}", f"接口要求登录 ({code}): {msg}"
            if code == 37 or any(k in msg for k in ("验证", "频繁", "异常", "限制", "滑块")):
                return True, f"CODE_{code}", f"接口触发风控 ({code}): {msg}"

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


async def ingest_boss_payload(
    payload: Union[Dict[str, Any], str],
    *,
    source_keyword: Optional[str] = None,
    save_option: Optional[str] = None,
    persist: bool = True,
) -> BossIngestResult:
    """Ingest a Boss Zhipin API payload (`job/detail.json` or `search/joblist.json`)."""
    if isinstance(payload, str):
        risk, code, reason = detect_boss_risk(payload)
        if risk:
            return BossIngestResult(
                status="risk_blocked",
                payload_type="html_or_text",
                risk_detected=True,
                risk_code=code,
                risk_reason=reason,
            )
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            return BossIngestResult(status="error", risk_reason=f"Invalid JSON payload: {exc}")

    if not isinstance(payload, dict):
        return BossIngestResult(status="error", risk_reason="Unsupported payload type")

    risk, code, reason = detect_boss_risk(payload)
    if risk:
        is_login = code in ("CODE_36", "CODE_401") or (reason and "登录" in reason)
        return BossIngestResult(
            status="login_required" if is_login else "risk_blocked",
            payload_type="api_error",
            risk_detected=True,
            risk_code=code,
            risk_reason=reason,
        )

    zp_data = payload.get("zpData") or {}
    with _scoped_ingest_context(source_keyword=source_keyword, save_option=save_option):
        # 1. Detail API: /wapi/zpgeek/job/detail.json
        if isinstance(zp_data, dict) and isinstance(zp_data.get("jobInfo"), dict):
            job_id = str(zp_data["jobInfo"].get("encryptId") or "").strip()
            if not job_id:
                return BossIngestResult(status="empty", payload_type="detail")
            if persist:
                await boss_store.update_boss_job_from_detail(zp_data)
            return BossIngestResult(
                status="ok",
                payload_type="detail",
                jobs_saved=1 if persist else 0,
                job_ids=[job_id],
            )

        # 2. Search API: /wapi/zpgeek/search/joblist.json
        job_list = zp_data.get("jobList") if isinstance(zp_data, dict) else None
        if isinstance(job_list, list):
            job_ids = [
                str(j.get("encryptJobId")).strip()
                for j in job_list
                if isinstance(j, dict) and j.get("encryptJobId")
            ]
            return BossIngestResult(
                status="ok" if job_ids else "empty",
                payload_type="search",
                jobs_saved=0,
                job_ids=job_ids,
            )

    return BossIngestResult(status="empty", payload_type="unknown")
