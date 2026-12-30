# -*- coding: utf-8 -*-
"""统一 CLI 入口：由内置 Agent 驱动 ego-lite 浏览器执行 Reddit 混合采集并落盘。"""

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
from media_platform.reddit.ego_agent import RedditEgoAgentConfig, run_reddit_ego_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="驱动已登录的 ego-lite 浏览器检索 Reddit 并实时解析落盘")
    parser.add_argument("--keywords", required=True, help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=5, help="单次任务最多采集的帖子数（默认 5）")
    parser.add_argument("--min-delay", type=float, default=3.0, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=8.0, help="最大随机间隔秒数")
    parser.add_argument("--space-name", default="reddit-ego-agent", help="ego-browser TaskSpace 名称")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "json", "jsonl", "excel"],
        help="覆盖存储格式",
    )
    parser.add_argument("--no-comments", action="store_true", help="跳过评论采集")
    parser.add_argument("--enable-sub-comments", action="store_true", help="同时展开嵌套二级子评论")
    parser.add_argument("--sort", default="relevance", help="排序: relevance|hot|top|new|comments")
    parser.add_argument("--time-range", default="all", help="时间范围: all|hour|day|week|month|year")
    parser.add_argument("--subreddit", default="", help="限定社区名称（可选）")
    return parser


async def _run(args: argparse.Namespace) -> int:
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if effective_save not in ("csv", "json", "jsonl", "excel"):
        effective_save = "jsonl"

    cfg = RedditEgoAgentConfig(
        keywords=keywords,
        max_notes=args.max_notes,
        min_delay_sec=args.min_delay,
        max_delay_sec=args.max_delay,
        space_name=args.space_name,
        save_option=effective_save,
        enable_comments=not args.no_comments,
        enable_sub_comments=args.enable_sub_comments,
        sort=args.sort,
        time_range=args.time_range,
        subreddit=args.subreddit,
    )
    report = await run_reddit_ego_agent(cfg)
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
