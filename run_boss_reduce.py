# -*- coding: utf-8 -*-
"""CLI 入口：执行 BOSS 实体归一化字典同步 + Reduce 全局深度研报生成。"""

import argparse
import asyncio
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_analyzer import compute_boss_insights, load_boss_records
from analytics.boss_llm_store import get_cached_llm_tags
from analytics.boss_normalizer import sync_norm_dictionary
from analytics.boss_reducer import generate_boss_reduce_report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="执行 BOSS 实体归一化与 Reduce 深度研报生成")
    parser.add_argument("--data-dir", default="data", help="数据根目录（默认 data）")
    parser.add_argument("--force", action="store_true", help="忽略缓存强制重新生成 Reduce 研报")
    parser.add_argument("--skip-normalize", action="store_true", help="跳过词典归一化同步")
    return parser


async def _run(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    db_path = data_dir / "boss" / "boss_llm_cache.db"

    if not args.skip_normalize:
        records = load_boss_records(data_dir)
        insights = compute_boss_insights(
            records,
            exclude_headhunter=True,
            active_only=True,
            min_samples=1,
            include_clean_records=True,
            llm_db_path=db_path,
        )
        clean_jobs = insights.get("clean_records") or []
        tags_map = get_cached_llm_tags(db_path)
        norm_res = await sync_norm_dictionary(clean_jobs, tags_map, db_path=db_path)
        print("归一化结果:", json.dumps(norm_res, ensure_ascii=False))

    rep = await generate_boss_reduce_report(
        data_dir=data_dir,
        db_path=db_path,
        force=args.force,
    )
    print(json.dumps({"status": rep.get("status"), "model": rep.get("model"), "updated_at": rep.get("updated_at")}, ensure_ascii=False))
    if rep.get("report_md"):
        print("\n" + rep["report_md"])
    return 0


def main() -> int:
    args = _build_parser().parse_args()
    try:
        return asyncio.run(_run(args))
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
