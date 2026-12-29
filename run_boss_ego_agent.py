# -*- coding: utf-8 -*-
"""统一 CLI 入口：由内置 Agent 驱动 ego-lite 浏览器执行 Boss 直聘混合采集并落盘。"""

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
from media_platform.boss.ego_agent import BossEgoAgentConfig, run_boss_ego_agent


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="驱动已登录的 ego-lite 浏览器检索 Boss 直聘并实时解析落盘")
    parser.add_argument("--keywords", required=True, help="搜索关键词，多个关键词用英文逗号分隔")
    parser.add_argument("--max-notes", type=int, default=5, help="单次任务最多点击采集的职位数（默认 5）")
    parser.add_argument("--min-delay", type=float, default=3.0, help="最小随机间隔秒数")
    parser.add_argument("--max-delay", type=float, default=8.0, help="最大随机间隔秒数")
    parser.add_argument("--space-name", default="boss-ego-agent", help="ego-browser TaskSpace 名称")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "json", "jsonl", "excel"],
        help="覆盖存储格式",
    )
    parser.add_argument("--city", default="100010000", help="城市编码，默认 100010000(全国)")
    parser.add_argument("--job-type", default="0", help="求职类型: 0|1901(全职)|1903(兼职)")
    parser.add_argument("--salary", default="0", help="薪资待遇编码: 0|402..407")
    parser.add_argument("--experience", default="0", help="工作经验编码: 0|101..108")
    parser.add_argument("--degree", default="0", help="学历要求编码: 0|202..209")
    parser.add_argument("--scale", default="0", help="公司规模编码: 0|301..306")
    parser.add_argument("--stage", default="0", help="融资阶段编码: 0|801..808")
    return parser


async def _run(args: argparse.Namespace) -> int:
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if effective_save not in ("csv", "json", "jsonl", "excel"):
        effective_save = "jsonl"

    cfg = BossEgoAgentConfig(
        keywords=keywords,
        max_notes=args.max_notes,
        min_delay_sec=args.min_delay,
        max_delay_sec=args.max_delay,
        space_name=args.space_name,
        save_option=effective_save,
        city=args.city,
        job_type=args.job_type,
        salary=args.salary,
        experience=args.experience,
        degree=args.degree,
        scale=args.scale,
        stage=args.stage,
    )
    report = await run_boss_ego_agent(cfg)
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
