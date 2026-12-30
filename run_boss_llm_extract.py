# -*- coding: utf-8 -*-
"""CLI 入口：通过 LiteLLM 增量抽取 BOSS 直聘干净岗位的业务场景与痛点并写入 SQLite 缓存。"""

import argparse
import asyncio
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_llm_extractor import extract_boss_jobs_with_llm


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="通过 LiteLLM 增量抽取 BOSS JD 业务场景与痛点")
    parser.add_argument("--data-dir", default="data", help="数据根目录（默认 data）")
    parser.add_argument("--limit", type=int, default=50, help="单次最多抽取条数（默认 50，0 表示全部未缓存）")
    parser.add_argument("--concurrency", type=int, default=4, help="并发请求数（默认 4）")
    parser.add_argument("--dry-run", action="store_true", help="仅统计待抽取数量，不实际调用大模型")
    parser.add_argument("--force-reextract", action="store_true", help="忽略缓存全量重抽（可用于补齐旧记录 raw_skills）")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    try:
        res = asyncio.run(
            extract_boss_jobs_with_llm(
                data_dir=Path(args.data_dir),
                limit=args.limit,
                concurrency=args.concurrency,
                dry_run=args.dry_run,
                force_reextract=args.force_reextract,
            )
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
