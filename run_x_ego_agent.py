# -*- coding: utf-8 -*-
"""统一 CLI 入口：由内置 Agent 驱动 ego-lite 浏览器执行 X (Twitter) 混合采集并落盘。"""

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
from media_platform.x.ego_agent import XEgoAgentConfig, run_x_ego_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="驱动已登录的 ego-lite 浏览器检索 X 并实时解析落盘")
    parser.add_argument("--keywords", required=True, help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=5, help="单次任务最多采集的推文数（默认 5）")
    parser.add_argument("--min-delay", type=float, default=3.0, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=8.0, help="最大随机间隔秒数")
    parser.add_argument("--space-name", default="x-ego-agent", help="ego-browser TaskSpace 名称")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "json", "jsonl", "excel"],
        help="覆盖存储格式",
    )
    parser.add_argument("--no-comments", action="store_true", help="跳过推文下方回复采集")
    parser.add_argument("--max-comment-scrolls", type=int, default=1, help="详情页回复滚动次数")
    parser.add_argument("--sort-tab", default="top", help="排序分类: top|live|image|video")
    parser.add_argument("--lang", default="all", help="语言过滤: all|zh|en|ja")
    parser.add_argument("--min-faves", type=int, default=0, help="最低点赞数")
    parser.add_argument("--min-retweets", type=int, default=0, help="最低转发数")
    parser.add_argument("--since", default="", help="起始日期 YYYY-MM-DD")
    parser.add_argument("--until", default="", help="截止日期 YYYY-MM-DD")
    return parser


async def _run(args: argparse.Namespace) -> int:
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if effective_save not in ("csv", "json", "jsonl", "excel"):
        effective_save = "jsonl"

    cfg = XEgoAgentConfig(
        keywords=keywords,
        max_notes=args.max_notes,
        min_delay_sec=args.min_delay,
        max_delay_sec=args.max_delay,
        space_name=args.space_name,
        save_option=effective_save,
        enable_comments=not args.no_comments,
        max_comment_scrolls=args.max_comment_scrolls,
        sort_tab=args.sort_tab,
        lang=args.lang,
        min_faves=args.min_faves,
        min_retweets=args.min_retweets,
        since=args.since,
        until=args.until,
    )
    report = await run_x_ego_agent(cfg)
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
