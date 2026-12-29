# -*- coding: utf-8 -*-
"""统一 CLI 入口：由内置 Agent 驱动 ego-lite 浏览器执行抖音混合采集并落盘。"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Optional

_PROJECT_ROOT = str(Path(__file__).resolve().parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import config
from database import db
from media_platform.douyin.ego_agent import DouyinEgoAgentConfig, run_douyin_ego_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="驱动已登录的 ego-lite 浏览器检索抖音并实时解析落盘")
    parser.add_argument("--keywords", required=True, help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=5, help="单次任务最多点击采集的视频数（默认 5）")
    parser.add_argument("--min-delay", type=float, default=3.0, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=8.0, help="最大随机间隔秒数")
    parser.add_argument("--space-name", default="dy-ego-agent", help="ego-browser TaskSpace 名称")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "db", "postgres", "json", "jsonl", "sqlite", "mongodb", "excel"],
        help="覆盖存储格式",
    )
    parser.add_argument("--no-comments", action="store_true", help="跳过一级评论落盘")
    parser.add_argument("--no-sub-comments", action="store_true", help="跳过二级子评论落盘")
    parser.add_argument("--enable-media", action="store_true", help="同步下载关联媒体")
    parser.add_argument("--max-comment-scrolls", type=int, default=0, help="评论区滚动次数")
    parser.add_argument("--sort-type", default="0", help="排序依据: 0(综合)|1(最多点赞)|2(最新发布)")
    parser.add_argument("--publish-time", default="0", help="发布时间: 0(不限)|1(一天内)|7(一周内)|180(半年内)")
    parser.add_argument("--duration", default="all", help="视频时长: all|under_1m|1_5m|over_5m")
    parser.add_argument("--search-scope", default="all", help="搜索范围: all|following|viewed|unviewed")
    parser.add_argument("--content-type", default="all", help="内容形式: all|video|image")
    return parser


async def _run(args: argparse.Namespace) -> int:
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if effective_save in ("db", "postgres", "sqlite"):
        await db.init_db()

    cfg = DouyinEgoAgentConfig(
        keywords=keywords,
        max_notes=args.max_notes,
        min_delay_sec=args.min_delay,
        max_delay_sec=args.max_delay,
        space_name=args.space_name,
        save_option=args.save_option,
        enable_comments=not args.no_comments,
        enable_sub_comments=not args.no_sub_comments,
        enable_media=args.enable_media,
        max_comment_scrolls=args.max_comment_scrolls,
        sort_type=args.sort_type,
        publish_time=args.publish_time,
        duration=args.duration,
        search_scope=args.search_scope,
        content_type=args.content_type,
    )
    report = await run_douyin_ego_agent(cfg)
    print(json.dumps(report.to_dict(), ensure_ascii=False))

    if report.status == "completed":
        return 0
    if report.status == "risk_blocked":
        return 2
    if report.status == "login_required":
        return 3
    return 1


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
