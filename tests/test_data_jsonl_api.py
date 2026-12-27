# -*- coding: utf-8 -*-
"""WebUI 数据接口对 .jsonl 列表与预览支持的单元测试。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from api.routers import data as data_router


def test_list_and_preview_jsonl_in_temp_dir(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(data_router, "DATA_DIR", tmp_path)

    jsonl_dir = tmp_path / "xhs" / "jsonl"
    jsonl_dir.mkdir(parents=True)
    sample = jsonl_dir / "search_contents_2026-12-27.jsonl"
    sample.write_text(
        "\n".join(
            [
                json.dumps({"note_id": "n1", "title": "笔记1"}, ensure_ascii=False),
                "   ",
                "{invalid-json-line}",
                json.dumps({"note_id": "n2", "title": "笔记2"}, ensure_ascii=False),
            ]
        ),
        encoding="utf-8",
    )

    client = TestClient(app)

    list_resp = client.get("/api/data/files", params={"platform": "xhs", "file_type": "jsonl"})
    assert list_resp.status_code == 200
    files = list_resp.json()["files"]
    assert len(files) == 1
    assert files[0]["name"] == "search_contents_2026-12-27.jsonl"
    assert files[0]["platform"] == "xhs"
    assert files[0]["type"] == "jsonl"
    assert files[0]["record_count"] == 3  # 3 条非空行

    preview_resp = client.get(
        "/api/data/files/xhs/jsonl/search_contents_2026-12-27.jsonl",
        params={"preview": True, "limit": 1, "offset": 1},
    )
    assert preview_resp.status_code == 200
    body = preview_resp.json()
    assert body["total"] == 2  # 跳过损坏行后共 2 条有效 JSON
    assert body["offset"] == 1
    assert body["limit"] == 1
    assert len(body["data"]) == 1
    assert body["data"][0]["note_id"] == "n2"


def test_preview_existing_crawled_jsonl_files():
    """直接使用仓库中现有采集到的 jsonl 数据验证接口可列出并预览。"""
    client = TestClient(app)
    list_resp = client.get("/api/data/files", params={"platform": "xhs", "file_type": "jsonl"})
    assert list_resp.status_code == 200
    files = list_resp.json()["files"]
    names = {f["name"] for f in files}
    assert "search_contents_2026-12-27.jsonl" in names
    assert "search_comments_2026-12-27.jsonl" in names

    preview_resp = client.get(
        "/api/data/files/xhs/jsonl/search_comments_2026-12-27.jsonl",
        params={"preview": True, "limit": 10, "offset": 10},
    )
    assert preview_resp.status_code == 200
    body = preview_resp.json()
    assert body["total"] >= 20
    assert len(body["data"]) == 10
