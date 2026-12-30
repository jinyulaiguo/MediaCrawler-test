# -*- coding: utf-8 -*-
"""统一 CLI 入口：由 ego-lite 浏览器采集 Chrome Web Store 扩展差评并降噪落盘。"""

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
from media_platform.cws.ego_agent import CwsEgoAgentConfig, run_cws_ego_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="通过 ego-lite 浏览器采集 Chrome Web Store 扩展差评")
    parser.add_argument("--mode", default="search", choices=["search", "detail"], help="采集模式: search|detail")
    parser.add_argument("--keywords", default="", help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--specified-ids", default="", help="指定扩展 ID 或商店链接，多个用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=30, help="单次任务最多保存的评论数（默认 30）")
    parser.add_argument("--max-apps", type=int, default=3, help="每个关键词最多检索前 N 个扩展（默认 3）")
    parser.add_argument("--lang", default="en", help="界面与评论语言: en|zh-CN|ja 等（默认 en）")
    parser.add_argument("--rating", default="1_3", choices=["1_3", "1_2", "1", "all"], help="星级过滤")
    parser.add_argument("--sort-by", default="recent", choices=["recent", "mosthelpful"], help="排序方式")
    parser.add_argument("--min-len", type=int, default=10, help="最小评论字符数过滤（默认 10）")
    parser.add_argument("--min-delay", type=float, default=1.5, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=3.5, help="最大随机间隔秒数")
    parser.add_argument("--space-name", default="cws-ego-agent", help="ego-browser TaskSpace 名称")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "json", "jsonl", "excel"],
        help="覆盖存储格式",
    )
    return parser


async def _run(args: argparse.Namespace) -> int:
    keywords = [k.strip() for k in (args.keywords or "").split(",") if k.strip()]
    specified_ids = [s.strip() for s in (args.specified_ids or "").split(",") if s.strip()]
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if effective_save not in ("csv", "json", "jsonl", "excel"):
        effective_save = "jsonl"

    cfg = CwsEgoAgentConfig(
        mode=args.mode,
        keywords=keywords,
        specified_ids=specified_ids,
        lang=args.lang,
        rating_filter=args.rating,
        sort_by=args.sort_by,
        min_content_len=max(0, args.min_len),
        max_apps_per_keyword=max(1, args.max_apps),
        max_notes=max(1, args.max_notes),
        min_delay_sec=max(0.2, args.min_delay),
        max_delay_sec=max(args.min_delay, args.max_delay),
        space_name=args.space_name,
        save_option=effective_save,
    )
    report = await run_cws_ego_agent(cfg)
    print(json.dumps(report.to_dict(), ensure_ascii=False))
    return 0 if report.status == "completed" else 1


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
