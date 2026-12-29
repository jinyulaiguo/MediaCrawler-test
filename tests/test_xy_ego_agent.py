# -*- coding: utf-8 -*-
"""Unit tests for Xianyu (Goofish) ego-lite ingest, agent config, and manager routing."""

import asyncio
import json

from api.schemas import CrawlerStartRequest, EngineEnum, PlatformEnum
from api.services.crawler_manager import CrawlerManager
from api.services.task_store import TaskStore
from media_platform.xianyu.ego_agent import XianyuEgoAgentConfig, _resolve_xy_filter_plan
from media_platform.xianyu.ingest import ingest_xianyu_payload


def test_ingest_xianyu_detail_and_persist(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "SAVE_DATA_OPTION", "jsonl", raising=False)
    monkeypatch.chdir(tmp_path)

    payload = {
        "ret": ["SUCCESS::调用成功"],
        "data": {
            "itemDO": {
                "itemId": 1109541963632,
                "title": "MacBook Air M3 测试",
                "desc": "成色极好，箱说全",
                "soldPrice": "3899.00",
                "originalPrice": "5999",
                "browseCnt": 120,
                "wantCnt": 15,
                "collectCnt": 8,
                "imageInfos": [{"url": "https://img.alicdn.com/a.jpg"}],
                "cpvLabels": [{"propertyName": "成色", "valueName": "几乎全新"}],
            },
            "sellerDO": {
                "sellerId": 2222511713856,
                "nick": "测试卖家",
                "city": "杭州",
                "userRegDay": 500,
                "hasSoldNumInteger": 12,
                "newGoodRatioRate": "100%",
                "zhimaLevelInfo": {"levelName": "信用极好"},
            },
        },
    }

    res = asyncio.run(ingest_xianyu_payload(payload, source_keyword="MacBook", save_option="jsonl"))
    assert res.status == "ok"
    assert res.payload_type == "detail"
    assert res.items_saved == 1
    assert res.item_ids == ["1109541963632"]

    files = list((tmp_path / "data" / "xianyu" / "jsonl").glob("search_MacBook_contents_*.jsonl"))
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert record["item_id"] == "1109541963632"
    assert record["sold_price"] == "3899.00"
    assert record["seller_city"] == "杭州"
    assert record["seller_credit"] == "信用极好"


def test_ingest_xianyu_risk_detection():
    risk_payload = {"ret": ["RGV587::哎哟喂,被挤爆啦,请稍后重试"]}
    res = asyncio.run(ingest_xianyu_payload(risk_payload, persist=False))
    assert res.status == "risk_blocked"
    assert res.risk_detected is True


def test_xy_filter_plan_and_manager_command(tmp_path):
    cfg = XianyuEgoAgentConfig(
        keywords=["MacBook"],
        sort_type="price_desc",
        price_min="1000",
        price_max="5000",
        quick_tags=["个人闲置", "包邮"],
    )
    plan = _resolve_xy_filter_plan(cfg)
    assert plan["sortLabel"] == "价格"
    assert plan["sortClicks"] == 2
    assert plan["priceMin"] == "1000"
    assert plan["priceMax"] == "5000"
    assert plan["quickTags"] == ["个人闲置", "包邮"]

    manager = CrawlerManager(task_store=TaskStore(db_path=tmp_path / "tasks.db"))
    req = CrawlerStartRequest(
        platforms=[PlatformEnum.XIANYU],
        engine=EngineEnum.EGO_LITE,
        keywords="MacBook",
        max_notes_count=3,
        xy_sort_type="latest",
        xy_price_min="500",
        xy_price_max="3000",
        xy_quick_tags="个人闲置,包邮",
    )
    cmd = manager._build_command(req, PlatformEnum.XIANYU.value)
    assert "run_xy_ego_agent.py" in cmd
    assert "--sort-type" in cmd and "latest" in cmd
    assert "--price-min" in cmd and "500" in cmd
    assert "--quick-tags" in cmd and "个人闲置,包邮" in cmd
    assert "--no-comments" not in cmd
