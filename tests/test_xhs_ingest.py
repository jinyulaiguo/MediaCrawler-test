# -*- coding: utf-8 -*-
"""XHS 无状态解析接入层（ego-lite 混合采集）单元测试。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from api.main import app
from media_platform.xhs.ingest import ingest_xhs_payload


def _build_note_html(note_id: str = "note123") -> str:
    state = {
        "note": {
            "noteDetailMap": {
                note_id: {
                    "note": {
                        "noteId": note_id,
                        "type": "normal",
                        "title": "测试笔记标题",
                        "desc": "测试笔记正文",
                        "time": 1700000000000,
                        "lastUpdateTime": 1700000001000,
                        "user": {"userId": "user_001", "nickname": "小红薯用户"},
                        "interactInfo": {
                            "likedCount": "12",
                            "collectedCount": "5",
                            "commentCount": "2",
                            "shareCount": "1",
                        },
                        "tagList": [{"type": "topic", "name": "效率工具"}],
                        "imageList": [{"urlDefault": "https://example.com/1.jpg"}],
                        "xsecToken": "tok_html",
                    }
                }
            }
        }
    }
    return f"<html><script>window.__INITIAL_STATE__={json.dumps(state, ensure_ascii=False)}</script></html>"


def _read_jsonl_files(base_dir: Path, pattern: str) -> list[dict]:
    files = list((base_dir / "data").rglob(pattern))
    records: list[dict] = []
    for file_path in files:
        for line in file_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
    return records


@pytest.mark.asyncio
async def test_ingest_note_html_auto_id_and_persist(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    html = _build_note_html("note_html_1")

    res = await ingest_xhs_payload(
        html,
        source_keyword="AI工作流",
        save_option="jsonl",
    )

    assert res.status == "ok"
    assert res.payload_type == "note_html"
    assert res.notes_saved == 1
    assert res.note_ids == ["note_html_1"]
    assert res.risk_detected is False

    records = _read_jsonl_files(tmp_path, "*contents*.jsonl")
    assert len(records) == 1
    assert records[0]["note_id"] == "note_html_1"
    assert records[0]["title"] == "测试笔记标题"
    assert records[0]["source_keyword"] == "AI工作流"
    assert records[0]["xsec_token"] == "tok_html"
    assert records[0]["tag_list"] == "效率工具"


@pytest.mark.asyncio
async def test_ingest_feed_json_and_search_json(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    feed_payload = {
        "code": 0,
        "success": True,
        "data": {
            "items": [
                {
                    "id": "feed_001",
                    "xsec_token": "tok_feed",
                    "note_card": {
                        "note_id": "feed_001",
                        "type": "normal",
                        "title": "Feed 笔记",
                        "desc": "详情内容",
                        "tag_list": [],
                        "user": {"user_id": "u1", "nickname": "作者A"},
                        "interact_info": {"liked_count": "10"},
                    },
                }
            ]
        },
    }
    feed_res = await ingest_xhs_payload(feed_payload, source_keyword="feed测试")
    assert feed_res.status == "ok"
    assert feed_res.payload_type == "feed_json"
    assert feed_res.notes_saved == 1

    search_payload = {
        "code": 0,
        "success": True,
        "data": {
            "items": [
                {"id": "rec_1", "model_type": "rec_query"},
                {
                    "id": "search_002",
                    "model_type": "note",
                    "xsec_token": "tok_search",
                    "note_card": {
                        "type": "normal",
                        "display_title": "搜索卡片标题",
                        "user": {"user_id": "u2", "nickname": "作者B"},
                        "interact_info": {"liked_count": "99"},
                    },
                },
            ]
        },
    }
    search_res = await ingest_xhs_payload(search_payload, source_keyword="搜索词")
    assert search_res.status == "ok"
    assert search_res.payload_type == "search_json"
    assert search_res.notes_saved == 1
    assert search_res.note_ids == ["search_002"]

    records = _read_jsonl_files(tmp_path, "*contents*.jsonl")
    assert len(records) == 2
    assert {r["note_id"] for r in records} == {"feed_001", "search_002"}
    search_rec = next(r for r in records if r["note_id"] == "search_002")
    assert search_rec["title"] == "搜索卡片标题"
    assert search_rec["xsec_token"] == "tok_search"


@pytest.mark.asyncio
async def test_ingest_comments_and_toggle(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    comment_payload = {
        "code": 0,
        "success": True,
        "data": {
            "comments": [
                {
                    "id": "c_1",
                    "content": "一级评论",
                    "create_time": 1700000000,
                    "like_count": 3,
                    "sub_comment_count": 1,
                    "user_info": {"user_id": "cu1", "nickname": "评论者1"},
                }
            ]
        },
    }
    # 关闭评论落盘时应跳过写入
    skipped = await ingest_xhs_payload(
        comment_payload, note_id="n1", enable_comments=False
    )
    assert skipped.payload_type == "comment_json"
    assert skipped.comments_saved == 0

    # 开启评论落盘
    saved = await ingest_xhs_payload(comment_payload, note_id="n1", enable_comments=True)
    assert saved.comments_saved == 1

    # 二级子评论受 enable_sub_comments 控制
    sub_payload = {
        "code": 0,
        "success": True,
        "data": {
            "comments": [
                {
                    "id": "sub_1",
                    "content": "二级回复",
                    "create_time": 1700000100,
                    "target_comment": {"id": "c_1"},
                    "user_info": {"user_id": "cu2", "nickname": "回复者"},
                }
            ]
        },
    }
    sub_skipped = await ingest_xhs_payload(
        sub_payload, note_id="n1", enable_sub_comments=False
    )
    assert sub_skipped.payload_type == "sub_comment_json"
    assert sub_skipped.comments_saved == 0

    sub_saved = await ingest_xhs_payload(
        sub_payload, note_id="n1", enable_sub_comments=True
    )
    assert sub_saved.comments_saved == 1

    comment_records = _read_jsonl_files(tmp_path, "*comments*.jsonl")
    assert len(comment_records) == 2
    sub_rec = next(c for c in comment_records if c["comment_id"] == "sub_1")
    assert sub_rec["parent_comment_id"] == "c_1"


@pytest.mark.asyncio
async def test_ingest_risk_detection_json_and_html():
    risk_json = {"code": 300011, "success": False, "msg": "账号异常，请稍后再试"}
    res_json = await ingest_xhs_payload(risk_json)
    assert res_json.status == "risk_blocked"
    assert res_json.risk_detected is True
    assert res_json.risk_code == "300011"

    risk_html = "<html><body>请完成滑动验证后继续访问</body></html>"
    res_html = await ingest_xhs_payload(risk_html)
    assert res_html.status == "risk_blocked"
    assert res_html.risk_detected is True
    assert res_html.risk_code == "HTML_CAPTCHA_OR_RISK"


def test_api_ingest_endpoint(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    prev_save = config.SAVE_DATA_OPTION
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/ingest/xhs",
            json={
                "payload": _build_note_html("api_note_1"),
                "source_keyword": "接口测试",
                "save_option": "jsonl",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["notes_saved"] == 1
        assert body["note_ids"] == ["api_note_1"]
    finally:
        config.SAVE_DATA_OPTION = prev_save


def test_cli_ingest_xhs(tmp_path: Path):
    sample_file = tmp_path / "note.html"
    sample_file.write_text(_build_note_html("cli_note_1"), encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parent.parent / "ingest_xhs.py"),
            str(sample_file),
            "--keyword",
            "cli测试",
            "--dry-run",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    out = json.loads(proc.stdout.strip())
    assert out["status"] == "ok"
    assert out["note_ids"] == ["cli_note_1"]


@pytest.mark.asyncio
async def test_topic_day_append_and_isolation(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    # 同一主题分两次写入 jsonl，应追加到同一个 search_AI工作流_contents_<day>.jsonl
    await ingest_xhs_payload(_build_note_html("t1_a"), source_keyword="AI/工作流", save_option="jsonl")
    await ingest_xhs_payload(_build_note_html("t1_b"), source_keyword="AI/工作流", save_option="jsonl")
    # 另一主题应写入独立文件
    await ingest_xhs_payload(_build_note_html("t2_a"), source_keyword="效率工具", save_option="jsonl")

    # 同主题 json 格式也应支持安全追加
    await ingest_xhs_payload(_build_note_html("j_a"), source_keyword="AI/工作流", save_option="json")
    await ingest_xhs_payload(_build_note_html("j_b"), source_keyword="AI/工作流", save_option="json")

    jsonl_files = sorted((tmp_path / "data" / "xhs" / "jsonl").glob("*.jsonl"))
    assert [f.name.rsplit("_", 1)[0] for f in jsonl_files] == [
        "search_AI_工作流_contents",
        "search_效率工具_contents",
    ]
    t1_lines = [l for l in jsonl_files[0].read_text(encoding="utf-8").splitlines() if l.strip()]
    t2_lines = [l for l in jsonl_files[1].read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(t1_lines) == 2
    assert len(t2_lines) == 1

    json_files = list((tmp_path / "data" / "xhs" / "json").glob("search_AI_工作流_contents_*.json"))
    assert len(json_files) == 1
    json_records = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert [r["note_id"] for r in json_records] == ["j_a", "j_b"]
