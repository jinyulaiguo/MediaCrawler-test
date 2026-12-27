# -*- coding: utf-8 -*-
"""独立 CLI 入口：解析 ego-lite 捕获的小红书原始 HTML / XHR JSON 并落盘。"""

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
from media_platform.xhs.ingest import PayloadType, ingest_xhs_payload


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="解析小红书原始 HTML 或 XHR JSON 载荷并写入存储层",
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        default="-",
        help="输入文件路径；传 '-' 或省略时从标准输入读取",
    )
    parser.add_argument(
        "--type",
        dest="payload_type",
        default="auto",
        choices=["auto", "note_html", "feed_json", "search_json", "comment_json", "sub_comment_json"],
        help="载荷类型（默认 auto 自动识别）",
    )
    parser.add_argument("--note-id", default=None, help="笔记 ID（评论或指定笔记时可选）")
    parser.add_argument("--xsec-token", default=None, help="附加 xsec_token")
    parser.add_argument("--keyword", default="", help="来源搜索关键词（写入 source_keyword）")
    parser.add_argument(
        "--save-option",
        default=None,
        choices=["csv", "db", "postgres", "json", "jsonl", "sqlite", "mongodb", "excel"],
        help="覆盖默认存储格式（默认跟随 config.SAVE_DATA_OPTION）",
    )
    parser.add_argument("--no-comments", action="store_true", help="跳过一级评论入库")
    parser.add_argument("--no-sub-comments", action="store_true", help="跳过二级子评论入库")
    parser.add_argument("--enable-media", action="store_true", help="同步下载关联图片/视频")
    parser.add_argument("--dry-run", action="store_true", help="仅解析不落盘")
    return parser


def _read_input(input_file: str) -> str:
    if input_file == "-":
        return sys.stdin.read()
    return Path(input_file).read_text(encoding="utf-8")


async def _run(args: argparse.Namespace) -> int:
    raw_content = _read_input(args.input_file)
    effective_save: Optional[str] = args.save_option or config.SAVE_DATA_OPTION
    if not args.dry_run and effective_save in ("db", "postgres", "sqlite"):
        await db.init_db()

    result = await ingest_xhs_payload(
        raw_content,
        payload_type=args.payload_type,  # type: ignore[arg-type]
        note_id=args.note_id,
        xsec_token=args.xsec_token,
        source_keyword=args.keyword,
        save_option=args.save_option,
        enable_comments=not args.no_comments,
        enable_sub_comments=not args.no_sub_comments,
        enable_media=args.enable_media,
        persist=not args.dry_run,
    )

    output = {
        "status": result.status,
        "payload_type": result.payload_type,
        "notes_saved": result.notes_saved,
        "comments_saved": result.comments_saved,
        "note_ids": result.note_ids,
        "risk_detected": result.risk_detected,
        "risk_code": result.risk_code,
        "risk_reason": result.risk_reason,
    }
    print(json.dumps(output, ensure_ascii=False))
    return 2 if result.risk_detected else 0


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
