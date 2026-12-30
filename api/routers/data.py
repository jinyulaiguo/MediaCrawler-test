# -*- coding: utf-8 -*-
# Copyright (c) 2025 relakkes@gmail.com
#
# This file is part of MediaCrawler project.
# Repository: https://github.com/NanmiCoder/MediaCrawler/blob/main/api/routers/data.py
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

import asyncio
import os
import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from analytics.boss_analyzer import compute_boss_insights, load_boss_records
from analytics.boss_reducer import generate_boss_reduce_report

router = APIRouter(prefix="/data", tags=["data"])

# Data directory
DATA_DIR = Path(__file__).parent.parent.parent / "data"


def get_file_info(file_path: Path) -> dict:
    """Get file information"""
    stat = file_path.stat()
    record_count = None

    # Try to get record count
    try:
        if file_path.suffix == ".json":
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    record_count = len(data)
        elif file_path.suffix.lower() == ".jsonl":
            with open(file_path, "r", encoding="utf-8") as f:
                record_count = sum(1 for line in f if line.strip())
        elif file_path.suffix == ".csv":
            with open(file_path, "r", encoding="utf-8") as f:
                record_count = sum(1 for _ in f) - 1  # Subtract header row
    except Exception:
        pass

    rel_path = file_path.relative_to(DATA_DIR)
    platform = rel_path.parts[0].lower() if len(rel_path.parts) > 1 else "other"

    return {
        "name": file_path.name,
        "path": str(rel_path),
        "platform": platform,
        "size": stat.st_size,
        "modified_at": stat.st_mtime,
        "record_count": record_count,
        "type": file_path.suffix[1:] if file_path.suffix else "unknown"
    }


@router.get("/files")
async def list_data_files(platform: Optional[str] = None, file_type: Optional[str] = None):
    """Get data file list"""
    if not DATA_DIR.exists():
        return {"files": []}

    files = []
    supported_extensions = {".json", ".jsonl", ".csv", ".xlsx", ".xls"}

    for root, dirs, filenames in os.walk(DATA_DIR):
        root_path = Path(root)
        for filename in filenames:
            file_path = root_path / filename
            if file_path.suffix.lower() not in supported_extensions:
                continue

            # Platform filter
            if platform:
                rel_path = str(file_path.relative_to(DATA_DIR))
                if platform.lower() not in rel_path.lower():
                    continue

            # Type filter
            if file_type and file_path.suffix[1:].lower() != file_type.lower():
                continue

            try:
                files.append(get_file_info(file_path))
            except Exception:
                continue

    # Sort by modification time (newest first)
    files.sort(key=lambda x: x["modified_at"], reverse=True)

    return {"files": files}


@router.get("/files/{file_path:path}")
async def get_file_content(
    file_path: str,
    preview: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Get file content or preview with offset/limit pagination"""
    full_path = DATA_DIR / file_path

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if not full_path.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    # Security check: ensure within DATA_DIR
    try:
        full_path.resolve().relative_to(DATA_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")

    if preview:
        # Return preview data
        try:
            if full_path.suffix == ".json":
                with open(full_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return {
                            "data": data[offset : offset + limit],
                            "total": len(data),
                            "offset": offset,
                            "limit": limit,
                        }
                    return {
                        "data": [data] if offset == 0 else [],
                        "total": 1,
                        "offset": offset,
                        "limit": limit,
                    }
            elif full_path.suffix.lower() == ".jsonl":
                rows = []
                total = 0
                with open(full_path, "r", encoding="utf-8") as f:
                    for line in f:
                        stripped = line.strip()
                        if not stripped:
                            continue
                        try:
                            obj = json.loads(stripped)
                        except json.JSONDecodeError:
                            continue
                        if offset <= total < offset + limit:
                            rows.append(obj)
                        total += 1
                return {"data": rows, "total": total, "offset": offset, "limit": limit}
            elif full_path.suffix == ".csv":
                import csv
                with open(full_path, "r", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    rows = []
                    total = 0
                    for row in reader:
                        if offset <= total < offset + limit:
                            rows.append(row)
                        total += 1
                    return {"data": rows, "total": total, "offset": offset, "limit": limit}
            elif full_path.suffix.lower() in (".xlsx", ".xls"):
                import pandas as pd
                df_count = pd.read_excel(full_path, usecols=[0])
                total = len(df_count)
                df = pd.read_excel(
                    full_path,
                    skiprows=range(1, offset + 1) if offset > 0 else None,
                    nrows=limit,
                )
                rows = df.where(pd.notnull(df), None).to_dict(orient='records')
                return {
                    "data": rows,
                    "total": total,
                    "offset": offset,
                    "limit": limit,
                    "columns": list(df.columns)
                }
            else:
                raise HTTPException(status_code=400, detail="Unsupported file type for preview")
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON file")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    else:
        # Return file download
        return FileResponse(
            path=full_path,
            filename=full_path.name,
            media_type="application/octet-stream"
        )


@router.get("/download/{file_path:path}")
async def download_file(file_path: str):
    """Download file"""
    full_path = DATA_DIR / file_path

    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if not full_path.is_file():
        raise HTTPException(status_code=400, detail="Not a file")

    # Security check
    try:
        full_path.resolve().relative_to(DATA_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")

    return FileResponse(
        path=full_path,
        filename=full_path.name,
        media_type="application/octet-stream"
    )


@router.get("/stats")
async def get_data_stats():
    """Get data statistics"""
    if not DATA_DIR.exists():
        return {"total_files": 0, "total_size": 0, "by_platform": {}, "by_type": {}}

    stats = {
        "total_files": 0,
        "total_size": 0,
        "by_platform": {},
        "by_type": {}
    }

    supported_extensions = {".json", ".jsonl", ".csv", ".xlsx", ".xls"}

    for root, dirs, filenames in os.walk(DATA_DIR):
        root_path = Path(root)
        for filename in filenames:
            file_path = root_path / filename
            if file_path.suffix.lower() not in supported_extensions:
                continue

            try:
                stat = file_path.stat()
                stats["total_files"] += 1
                stats["total_size"] += stat.st_size

                # Statistics by type
                file_type = file_path.suffix[1:].lower()
                stats["by_type"][file_type] = stats["by_type"].get(file_type, 0) + 1

                # Statistics by platform (inferred from top-level directory under DATA_DIR)
                rel_parts = file_path.relative_to(DATA_DIR).parts
                top_dir = rel_parts[0].lower() if rel_parts else ""
                platform_map = {
                    "xhs": "xhs",
                    "dy": "dy",
                    "douyin": "dy",
                    "ks": "ks",
                    "kuaishou": "ks",
                    "bili": "bili",
                    "bilibili": "bili",
                    "wb": "wb",
                    "weibo": "wb",
                    "tieba": "tieba",
                    "zhihu": "zhihu",
                    "xianyu": "xy",
                    "xy": "xy",
                    "boss": "boss",
                    "x": "x",
                    "reddit": "reddit",
                    "appstore": "appstore",
                    "cws": "cws",
                    "g2": "g2",
                }
                norm_platform = platform_map.get(top_dir)
                if norm_platform:
                    stats["by_platform"][norm_platform] = stats["by_platform"].get(norm_platform, 0) + 1
            except Exception:
                continue

    return stats


@router.get("/boss/insights")
async def get_boss_insights(
    exclude_headhunter: bool = Query(default=True),
    active_only: bool = Query(default=True),
    min_samples: int = Query(default=1, ge=1, le=50),
):
    """Return cleaned BOSS Zhipin salary matrix, noise counts, and skill premium insights."""
    records = await asyncio.to_thread(load_boss_records, DATA_DIR)
    return await asyncio.to_thread(
        compute_boss_insights,
        records,
        exclude_headhunter=exclude_headhunter,
        active_only=active_only,
        min_samples=min_samples,
        include_clean_records=False,
        llm_db_path=DATA_DIR / "boss" / "boss_llm_cache.db",
    )


class BossReduceRequest(BaseModel):
    exclude_headhunter: bool = True
    active_only: bool = True
    min_samples: int = 1
    force: bool = False


@router.post("/boss/insights/reduce")
async def generate_boss_insights_reduce(body: BossReduceRequest):
    """Trigger Stage 3 Reduce report generation (cache-first unless force=True)."""
    try:
        return await generate_boss_reduce_report(
            data_dir=DATA_DIR,
            db_path=DATA_DIR / "boss" / "boss_llm_cache.db",
            exclude_headhunter=body.exclude_headhunter,
            active_only=body.active_only,
            min_samples=max(1, body.min_samples),
            force=body.force,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=500, detail="生成深度研报时发生内部错误，请查看服务端日志")
