# -*- coding: utf-8 -*-
"""统一 CLI 入口：基于 App Store 公开 iTunes/RSS API 采集竞品差评并降噪落盘。"""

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
from media_platform.appstore.api_agent import AppStoreAgentConfig, run_appstore_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="通过 App Store 官方检索与评论 RSS 接口采集竞品差评")
    parser.add_argument("--mode", default="search", choices=["search", "detail"], help="采集模式: search|detail")
    parser.add_argument("--keywords", default="", help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--specified-ids", default="", help="指定 App ID 或 App Store 链接，多个用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=50, help="单次任务最多保存的评论数（默认 50）")
    parser.add_argument("--max-apps", type=int, default=5, help="每个关键词最多检索前 N 个 App（默认 5）")
    parser.add_argument("--country", default="us", help="App Store 国家区: us|cn|gb|jp 等（默认 us）")
    parser.add_argument("--rating", default="1_3", choices=["1_3", "1_2", "1", "all"], help="星级过滤: 1_3|1_2|1|all")
    parser.add_argument("--sort-by", default="mostrecent", choices=["mostrecent", "mosthelpful"], help="排序方式")
    parser.add_argument("--min-len", type=int, default=10, help="最小评论字符数过滤（默认 10，0 表示不过滤）")
    parser.add_argument("--min-delay", type=float, default=0.3, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=1.0, help="最大随机间隔秒数")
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

    cfg = AppStoreAgentConfig(
        mode=args.mode,
        keywords=keywords,
        specified_ids=specified_ids,
        country=args.country,
        rating_filter=args.rating,
        sort_by=args.sort_by,
        min_content_len=max(0, args.min_len),
        max_apps_per_keyword=max(1, args.max_apps),
        max_notes=max(1, args.max_notes),
        min_delay_sec=max(0.0, args.min_delay),
        max_delay_sec=max(args.min_delay, args.max_delay),
        save_option=effective_save,
    )
    report = await run_appstore_agent(cfg)
    print(json.dumps(report.to_dict(), ensure_ascii=False))
    return 0 if report.status == "completed" else 1


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
