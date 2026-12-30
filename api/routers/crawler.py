# -*- coding: utf-8 -*-
# Copyright (c) 2025 relakkes@gmail.com
#
# This file is part of MediaCrawler project.
# Repository: https://github.com/NanmiCoder/MediaCrawler/blob/main/api/routers/crawler.py
# GitHub: https://github.com/NanmiCoder
# Licensed under NON-COMMERCIAL LEARNING LICENSE 1.1
#
# 声明：本代码仅供学习和研究目的使用。使用者应遵守以下原则：
# 1. 不得用于任何商业用途。
# 2. 使用时应遵守目标平台的使用条款和robots.txt规则。
# 3. 不得进行大规模爬取或对平台造成运营干扰。
# 4. 应合理控制请求频率，避免给目标平台带来不必要的负担。
# 5. 不得用于任何非法或不当的用途。
#
# 详细许可条款请参阅项目根目录下的LICENSE文件。
# 使用本代码即表示您同意遵守上述原则和LICENSE中的所有条款。

from typing import Optional
from fastapi import APIRouter, HTTPException

from ..schemas import CrawlerStartRequest, CrawlerStatusResponse
from ..services import crawler_manager

router = APIRouter(prefix="/crawler", tags=["crawler"])


@router.post("/start")
async def start_crawler(request: CrawlerStartRequest):
    """Submit a single-platform crawler task (queued per platform)."""
    if request.platforms and len(set(request.platforms)) > 1:
        raise HTTPException(status_code=400, detail="一次只能配置并提交一个平台")
    if request.crawler_type.value == "search" and not (request.keywords or "").strip():
        raise HTTPException(status_code=400, detail="至少需要提供一个搜索关键词")
    if request.crawler_type.value == "detail" and not (request.specified_ids or "").strip():
        raise HTTPException(status_code=400, detail="详情模式至少需要提供一个目标 ID 或链接")
    tasks = await crawler_manager.submit_tasks(request)
    if not tasks:
        raise HTTPException(status_code=500, detail="Failed to submit crawler tasks")

    return {
        "status": "ok",
        "message": f"Submitted {len(tasks)} task(s)",
        "tasks": tasks,
    }


@router.post("/stop")
async def stop_crawler(task_id: Optional[str] = None):
    """Stop a specific task or all active/queued crawler tasks."""
    success = await crawler_manager.stop(task_id=task_id)
    if not success:
        raise HTTPException(status_code=400, detail="No matching active or queued task")

    return {"status": "ok", "message": "Crawler stopped successfully"}


@router.get("/status", response_model=CrawlerStatusResponse)
async def get_crawler_status():
    """Get aggregated crawler status."""
    return crawler_manager.get_status()


@router.get("/logs")
async def get_logs(task_id: Optional[str] = None, limit: int = 100):
    """Get recent logs (optionally filtered by task_id)."""
    logs = crawler_manager.get_logs(task_id=task_id, limit=limit)
    return {"logs": [log.model_dump() for log in logs]}


@router.get("/tasks")
async def list_tasks(limit: int = 100):
    """List persisted crawler tasks ordered by newest first."""
    return {"tasks": crawler_manager.list_tasks(limit=limit)}


@router.post("/tasks/{task_id}/start")
async def start_existing_task(task_id: str):
    """Manually start or re-run a persisted task."""
    task = await crawler_manager.start_existing_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "ok", "task": task}


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str):
    """Delete a non-active task record."""
    deleted = crawler_manager.delete_task(task_id)
    if not deleted:
        raise HTTPException(status_code=400, detail="Task not found or currently active")
    return {"status": "ok"}
