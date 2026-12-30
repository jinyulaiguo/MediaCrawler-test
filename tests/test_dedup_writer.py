# -*- coding: utf-8 -*-
"""Tests for primary-key upsert deduplication in AsyncFileWriter and skip_existing in ego_agent."""

import asyncio
import csv
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import config
from media_platform.xhs import ego_agent
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var


def test_async_file_writer_upsert_jsonl_json_csv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "SAVE_DATA_PATH", str(tmp_path))
    tok = source_keyword_var.set("AI工作流")

    async def _run():
        writer = AsyncFileWriter(platform="xhs", crawler_type="search")

        # JSONL upsert
        await writer.write_to_jsonl({"note_id": "n1", "title": "old", "liked_count": "10"}, "contents")
        await writer.write_to_jsonl({"note_id": "n2", "title": "second", "liked_count": "5"}, "contents")
        await writer.write_to_jsonl({"note_id": "n1", "title": "new", "liked_count": "99"}, "contents")

        jsonl_path = Path(writer._get_file_path("jsonl", "contents"))
        lines = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert len(lines) == 2
        assert lines[0]["title"] == "new" and lines[0]["liked_count"] == "99"
        assert lines[1]["note_id"] == "n2"
        assert writer.get_existing_raw_ids("jsonl", "contents") == {"n1", "n2"}

        # JSON upsert
        await writer.write_single_item_to_json({"note_id": "n1", "liked_count": "1"}, "contents")
        await writer.write_single_item_to_json({"note_id": "n1", "liked_count": "88"}, "contents")
        json_path = Path(writer._get_file_path("json", "contents"))
        json_rows = json.loads(json_path.read_text(encoding="utf-8"))
        assert len(json_rows) == 1
        assert json_rows[0]["liked_count"] == "88"

        # CSV upsert
        await writer.write_to_csv({"note_id": "n1", "liked_count": "2"}, "contents")
        await writer.write_to_csv({"note_id": "n2", "liked_count": "3"}, "contents")
        await writer.write_to_csv({"note_id": "n1", "liked_count": "77"}, "contents")
        csv_path = Path(writer._get_file_path("csv", "contents"))
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            csv_rows = list(csv.DictReader(f))
        assert len(csv_rows) == 2
        assert csv_rows[0]["liked_count"] == "77"

    try:
        asyncio.run(_run())
    finally:
        source_keyword_var.reset(tok)


def test_ego_agent_skips_existing_note_ids_without_clicking(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "SAVE_DATA_PATH", str(tmp_path))
    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl")
    tok = source_keyword_var.set("AI工作流")

    async def _run():
        writer = AsyncFileWriter(platform="xhs", crawler_type="search")
        await writer.write_to_jsonl({"note_id": "already_1", "title": "cached"}, "contents")

        detail_calls: list[str] = []

        async def fake_run_ego_nodejs(script: str, timeout_sec: int = 60):
            if "search_result" in script:
                return {
                    "loginRequired": False,
                    "hitRisk": None,
                    "cards": [
                        {"note_id": "already_1", "href": "/explore/already_1", "xsec_token": ""},
                        {"note_id": "fresh_2", "href": "/explore/fresh_2", "xsec_token": "tok2"},
                    ],
                    "captured": [],
                }
            if "NOTE_ID" in script:
                detail_calls.append(script)
                return {
                    "found": True,
                    "noteId": "fresh_2",
                    "loginRequired": False,
                    "hitRisk": None,
                    "captured": [],
                    "html": None,
                }
            return {"finished": True}

        monkeypatch.setattr(ego_agent, "_run_ego_nodejs", fake_run_ego_nodejs)
        monkeypatch.setattr(ego_agent, "_ingest_captured_items", AsyncMock(return_value=False))

        report = await ego_agent.run_xhs_ego_agent(
            ego_agent.XhsEgoAgentConfig(
                keywords=["AI工作流"],
                max_notes=2,
                min_delay_sec=0.0,
                max_delay_sec=0.0,
                save_option="jsonl",
                skip_existing=True,
            )
        )
        assert report.notes_visited == 1
        assert len(detail_calls) == 1
        assert "fresh_2" in detail_calls[0]
        assert "already_1" not in detail_calls[0]

    try:
        asyncio.run(_run())
    finally:
        source_keyword_var.reset(tok)


def test_crawl_time_stamp_and_cross_file_historical_dedup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "SAVE_DATA_PATH", str(tmp_path), raising=False)
    tok = source_keyword_var.set("AI")
    try:
        writer = AsyncFileWriter(platform="boss", crawler_type="search")
        asyncio.run(writer.write_to_jsonl({"job_id": "job_today", "title": "A"}, "contents"))

        jsonl_path = Path(writer._get_file_path("jsonl", "contents"))
        rec = json.loads(jsonl_path.read_text(encoding="utf-8").strip())
        assert "crawl_date" in rec and len(rec["crawl_date"]) == 10
        assert "crawl_time" in rec and len(rec["crawl_time"]) == 19

        # Simulate another day & another keyword file in jsonl and json
        old_file = tmp_path / "boss" / "jsonl" / "search_大模型_contents_2026-12-20.jsonl"
        old_file.write_text(json.dumps({"job_id": "job_old_kw"}) + "\n", encoding="utf-8")

        json_dir = tmp_path / "boss" / "json"
        json_dir.mkdir(parents=True, exist_ok=True)
        (json_dir / "search_算法_contents_2026-12-19.json").write_text(
            json.dumps([{"job_id": "job_old_json"}]), encoding="utf-8"
        )

        # Switch to a brand new keyword and verify all historical IDs are detected
        source_keyword_var.set("新关键词")
        new_writer = AsyncFileWriter(platform="boss", crawler_type="search")
        all_ids = new_writer.get_all_existing_raw_ids("contents")
        assert {"job_today", "job_old_kw", "job_old_json"}.issubset(all_ids)
    finally:
        source_keyword_var.reset(tok)
