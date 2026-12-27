# -*- coding: utf-8 -*-
"""面向 ego-lite 混合采集的无状态解析接入路由。"""

from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import APIRouter
from pydantic import BaseModel, Field

from api.schemas import SaveDataOptionEnum
from media_platform.xhs.ingest import PayloadType, ingest_xhs_payload

router = APIRouter(prefix="/ingest", tags=["ingest"])


class XhsIngestRequest(BaseModel):
    """小红书原始 HTML / XHR JSON 解析入库请求。"""

    payload: Union[str, Dict[str, Any]] = Field(
        ...,
        description="捕获到的原始页面 HTML 字符串或 XHR/Fetch 原始 JSON 对象",
    )
    payload_type: PayloadType = Field(
        default="auto",
        description="载荷类型，默认 auto 自动识别",
    )
    note_id: Optional[str] = Field(
        default=None,
        description="笔记 ID（解析评论或需指定笔记时可选传入）",
    )
    xsec_token: Optional[str] = Field(
        default=None,
        description="附加的 xsec_token（载荷自带时优先使用载荷值）",
    )
    source_keyword: str = Field(
        default="",
        description="来源搜索关键词，将写入落盘记录的 source_keyword 字段",
    )
    save_option: Optional[SaveDataOptionEnum] = Field(
        default=None,
        description="覆盖存储格式（默认使用 config.SAVE_DATA_OPTION，即 jsonl）",
    )
    enable_comments: bool = Field(default=True, description="是否落盘一级评论")
    enable_sub_comments: bool = Field(default=True, description="是否落盘二级子评论")
    enable_media: bool = Field(default=False, description="是否同步下载媒体资源（默认关闭）")
    persist: bool = Field(default=True, description="是否持久化落盘，False 时仅做解析预览")


class XhsIngestResponse(BaseModel):
    """小红书解析入库响应，包含风控熔断信号以便 ego-lite 及时暂停。"""

    status: Literal["ok", "risk_blocked", "empty", "error"]
    payload_type: str
    notes_saved: int = 0
    comments_saved: int = 0
    note_ids: List[str] = Field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    risk_reason: Optional[str] = None


@router.post("/xhs", response_model=XhsIngestResponse)
async def ingest_xhs(request: XhsIngestRequest) -> XhsIngestResponse:
    """接收 ego-lite 捕获的小红书原始 HTML/JSON，完成确定性提取与落盘。"""
    result = await ingest_xhs_payload(
        request.payload,
        payload_type=request.payload_type,
        note_id=request.note_id,
        xsec_token=request.xsec_token,
        source_keyword=request.source_keyword,
        save_option=request.save_option.value if request.save_option else None,
        enable_comments=request.enable_comments,
        enable_sub_comments=request.enable_sub_comments,
        enable_media=request.enable_media,
        persist=request.persist,
    )
    return XhsIngestResponse(
        status=result.status,
        payload_type=result.payload_type,
        notes_saved=result.notes_saved,
        comments_saved=result.comments_saved,
        note_ids=result.note_ids,
        risk_detected=result.risk_detected,
        risk_code=result.risk_code,
        risk_reason=result.risk_reason,
    )
