# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）闲鱼确定性采集 Agent。"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.xianyu.ingest import ingest_xianyu_payload
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"

_DETAIL_HOOK_JS = """
(() => {
  if (window.__mc_xy_detail_hook) return;
  window.__mc_xy_detail_hook = true;
  window.__mc_xy_detail_captured = [];
  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function(method, url, ...rest) {
    this.__mc_url = url;
    return origOpen.apply(this, [method, url, ...rest]);
  };
  XMLHttpRequest.prototype.send = function(...args) {
    this.addEventListener("load", function() {
      const u = this.__mc_url || "";
      if (u.includes("idle.pc.detail") && typeof this.responseText === "string") {
        try {
          window.__mc_xy_detail_captured.push(JSON.parse(this.responseText));
        } catch (_) {}
      }
    });
    return origSend.apply(this, args);
  };
})();
"""

_SORT_LABEL_MAP = {
    "default": "综合",
    "price_drop": "新降价",
    "latest": "新发布",
    "price_asc": "价格",
    "price_desc": "价格",
}


@dataclass
class XianyuEgoAgentConfig:
    """ego-lite 闲鱼采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "xy-ego-agent"
    save_option: Optional[str] = None
    skip_existing: bool = True
    sort_type: str = "default"  # default | price_drop | latest | price_asc | price_desc
    price_min: str = ""
    price_max: str = ""
    quick_tags: List[str] = field(default_factory=list)


@dataclass
class XianyuEgoAgentReport:
    """闲鱼采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    items_visited: int = 0
    items_saved: int = 0
    item_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _resolve_xy_filter_plan(cfg: XianyuEgoAgentConfig) -> Dict[str, Any]:
    sort_label = _SORT_LABEL_MAP.get(cfg.sort_type, "综合")
    return {
        "sortLabel": sort_label if cfg.sort_type != "default" else "",
        "sortClicks": 2 if cfg.sort_type == "price_desc" else (1 if cfg.sort_type != "default" else 0),
        "priceMin": str(cfg.price_min or "").strip(),
        "priceMax": str(cfg.price_max or "").strip(),
        "quickTags": [t.strip() for t in (cfg.quick_tags or []) if t and t.strip()],
    }


def _build_search_round_script(
    space_name: str,
    keyword: str,
    max_items: int,
    filter_plan: Optional[Dict[str, Any]] = None,
) -> str:
    search_url = f"https://www.goofish.com/search?q={urllib.parse.quote(keyword)}"
    plan_json = json.dumps(filter_plan or {}, ensure_ascii=False)
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let task;
try {{
  task = await useTaskSpace({json.dumps(space_name)});
}} catch (_) {{
  task = await createTaskSpace({json.dumps(space_name)});
}}
const page = task.page("p1");
await page.goto({json.dumps(search_url)}, {{ waitUntil: "domcontentloaded" }});
await sleep(3000);

const plan = {plan_json};

// 1. 排序切换
if (plan.sortLabel && plan.sortClicks > 0) {{
  for (let c = 0; c < plan.sortClicks; c++) {{
    await page.evaluate((label) => {{
      const els = Array.from(document.querySelectorAll("div, span, a, button"))
        .filter((el) => (el.innerText || "").trim() === label && el.children.length === 0);
      if (els.length > 0) els[0].click();
    }}, plan.sortLabel);
    await sleep(1500);
  }}
}}

// 2. 快捷标签筛选（如 个人闲置 / 包邮 / 全新 等）
if (Array.isArray(plan.quickTags) && plan.quickTags.length > 0) {{
  for (const tag of plan.quickTags) {{
    await page.evaluate((label) => {{
      const els = Array.from(document.querySelectorAll("div, span, a, button"))
        .filter((el) => (el.innerText || "").trim() === label && el.children.length === 0);
      if (els.length > 0) els[0].click();
    }}, tag);
    await sleep(1200);
  }}
}}

// 3. 价格区间筛选
if (plan.priceMin || plan.priceMax) {{
  await page.evaluate(({{ minP, maxP }}) => {{
    const inputs = Array.from(document.querySelectorAll('input[placeholder*="¥"], input[placeholder*="价格"], input[type="number"]'));
    const setVal = (el, val) => {{
      if (!el || !val) return;
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
      setter.call(el, val);
      el.dispatchEvent(new Event("input", {{ bubbles: true }}));
      el.dispatchEvent(new Event("change", {{ bubbles: true }}));
    }};
    if (inputs[0] && minP) setVal(inputs[0], minP);
    if (inputs[1] && maxP) setVal(inputs[1], maxP);
    const confirmBtn = Array.from(document.querySelectorAll("div, span, button"))
      .find((el) => (el.innerText || "").trim() === "确定" && el.children.length === 0);
    if (confirmBtn) confirmBtn.click();
  }}, {{ minP: plan.priceMin, maxP: plan.priceMax }});
  await sleep(2000);
}}

// 4. 提取搜索结果卡片 ID 与页面状态
const res = await page.evaluate((limit) => {{
  const text = document.body ? document.body.innerText : "";
  const loginRequired = !!document.querySelector('iframe[src*="login.taobao"], iframe[src*="mini_login"]');
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const seen = new Set();
  const cards = [];
  const anchors = Array.from(document.querySelectorAll('a[href*="/item?id="]'));
  for (const a of anchors) {{
    try {{
      const u = new URL(a.href, location.origin);
      const id = u.searchParams.get("id");
      if (id && !seen.has(id)) {{
        seen.add(id);
        cards.push({{ item_id: id, url: u.toString() }});
        if (cards.length >= limit) break;
      }}
    }} catch (_) {{}}
  }}
  return {{ loginRequired, hitRisk, cards }};
}}, {max_items});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_next_page_step_script(space_name: str, max_items: int) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");

const clickedNext = await page.evaluate(() => {{
  const nextBtn =
    document.querySelector('.ant-pagination-next:not(.ant-pagination-disabled) button, .ant-pagination-next:not(.ant-pagination-disabled)') ||
    Array.from(document.querySelectorAll('button, a, span')).find(
      (el) => (el.innerText || '').trim() === '下一页' && !el.disabled
    );
  if (nextBtn) {{
    nextBtn.scrollIntoView({{ block: 'center' }});
    nextBtn.click();
    return true;
  }}
  window.scrollBy(0, 1200);
  return false;
}});
await sleep(clickedNext ? 2600 : 1800);

const res = await page.evaluate((limit) => {{
  const text = document.body ? document.body.innerText : "";
  const loginRequired = !!document.querySelector('iframe[src*="login.taobao"], iframe[src*="mini_login"]');
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const seen = new Set();
  const cards = [];
  const anchors = Array.from(document.querySelectorAll('a[href*="/item?id="]'));
  for (const a of anchors) {{
    try {{
      const u = new URL(a.href, location.origin);
      const id = u.searchParams.get("id");
      if (id && !seen.has(id)) {{
        seen.add(id);
        cards.push({{ item_id: id, url: u.toString() }});
        if (cards.length >= limit) break;
      }}
    }} catch (_) {{}}
  }}
  return {{ loginRequired, hitRisk, cards, clickedNext }};
}}, {max_items});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_detail_round_script(space_name: str, item_url: str) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const detailPage = await task.newPage();

await detailPage.cdp("Page.addScriptToEvaluateOnNewDocument", {{
  source: {json.dumps(_DETAIL_HOOK_JS)}
}});
await detailPage.goto({json.dumps(item_url)}, {{ waitUntil: "domcontentloaded" }});
await sleep(3000);

const res = await detailPage.evaluate(() => {{
  const text = document.body ? document.body.innerText : "";
  const loginRequired = !!document.querySelector('iframe[src*="login.taobao"], iframe[src*="mini_login"]');
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
  const captured = Array.isArray(window.__mc_xy_detail_captured) ? window.__mc_xy_detail_captured : [];
  return {{ loginRequired, hitRisk, captured }};
}});

await detailPage.close();
console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_next_page_step_script(space_name: str, max_items: int) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");

const clickedNext = await page.evaluate(() => {{
  const nextBtn =
    document.querySelector('.ant-pagination-next:not(.ant-pagination-disabled) button, .ant-pagination-next:not(.ant-pagination-disabled)') ||
    Array.from(document.querySelectorAll('button, a, span')).find(
      (el) => (el.innerText || '').trim() === '下一页' && !el.disabled
    );
  if (nextBtn) {{
    nextBtn.scrollIntoView({{ block: 'center' }});
    nextBtn.click();
    return true;
  }}
  window.scrollBy(0, 1200);
  return false;
}});
await sleep(clickedNext ? 2600 : 1800);

const res = await page.evaluate((limit) => {{
  const text = document.body ? document.body.innerText : "";
  const loginRequired = !!document.querySelector('iframe[src*="login.taobao"], iframe[src*="mini_login"]');
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const seen = new Set();
  const cards = [];
  const anchors = Array.from(document.querySelectorAll('a[href*="/item?id="]'));
  for (const a of anchors) {{
    try {{
      const u = new URL(a.href, location.origin);
      const id = u.searchParams.get("id");
      if (id && !seen.has(id)) {{
        seen.add(id);
        cards.push({{ item_id: id, url: u.toString() }});
        if (cards.length >= limit) break;
      }}
    }} catch (_) {{}}
  }}
  return {{ loginRequired, hitRisk, cards, clickedNext }};
}}, {max_items});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_finish_space_script(space_name: str) -> str:
    return f"""
try {{
  const task = await useTaskSpace({json.dumps(space_name)});
  await task.finish({{ keep: [] }});
}} catch (_) {{}}
console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify({{ finished: true }}));
"""


async def _run_ego_nodejs(script: str, timeout_sec: float = 90.0) -> Dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        "ego-browser",
        "nodejs",
        "-e",
        script,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except asyncio.TimeoutError:
        proc.kill()
        raise RuntimeError(f"ego-browser nodejs 执行超时 ({timeout_sec}s)")

    stdout_text = stdout_b.decode("utf-8", errors="replace")
    stderr_text = stderr_b.decode("utf-8", errors="replace")

    for text_block in (stdout_text, stderr_text):
        for line in reversed(text_block.splitlines()):
            idx = line.find(_RESULT_PREFIX)
            if idx != -1:
                return json.loads(line[idx + len(_RESULT_PREFIX):])

    raise RuntimeError(
        f"ego-browser nodejs 未返回有效结果 (exit={proc.returncode}): {stderr_text or stdout_text}"
    )


async def run_xianyu_ego_agent(cfg: XianyuEgoAgentConfig) -> XianyuEgoAgentReport:
    """运行基于 ego-lite 的闲鱼确定性混合采集循环。"""
    report = XianyuEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.items_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.items_visited
            existing_ids: set[str] = set()
            effective_save = cfg.save_option or config.SAVE_DATA_OPTION
            if cfg.skip_existing and effective_save in ("jsonl", "json", "csv"):
                tok = source_keyword_var.set(keyword)
                try:
                    writer = AsyncFileWriter(platform="xianyu", crawler_type="search")
                    existing_ids = writer.get_all_existing_raw_ids("contents")
                finally:
                    source_keyword_var.reset(tok)

            card_fetch_limit = max(remaining, remaining + len(existing_ids)) if cfg.skip_existing else remaining
            utils.logger.info(f"[xy.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            filter_plan = _resolve_xy_filter_plan(cfg)
            search_res = await _run_ego_nodejs(
                _build_search_round_script(
                    cfg.space_name,
                    keyword,
                    card_fetch_limit,
                    filter_plan=filter_plan,
                )
            )
            report.keywords_processed += 1

            if search_res.get("loginRequired"):
                report.status = "login_required"
                report.message = "检测到闲鱼未登录或弹出登录框，请先在 ego-lite 人工登录后重试"
                return report

            if search_res.get("hitRisk"):
                report.status = "risk_blocked"
                report.risk_detected = True
                report.risk_code = "DOM_RISK_MARKER"
                report.message = f"搜索页检测到风控提示: {search_res['hitRisk']}"
                return report

            seen_in_search: set[str] = set()
            max_pages = min(60, max(5, cfg.max_notes // 10 + 4))
            stale_pages = 0
            cards = search_res.get("cards", [])

            for page_idx in range(max_pages + 1):
                new_cards_found = False
                for card in cards:
                    if report.items_visited >= cfg.max_notes:
                        break

                    item_id = card["item_id"]
                    if item_id in seen_in_search:
                        continue
                    seen_in_search.add(item_id)
                    new_cards_found = True

                    if cfg.skip_existing and item_id in existing_ids:
                        utils.logger.info(f"[xy.ego_agent] 商品 {item_id} 今日已采集，跳过点击")
                        continue

                    delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                    utils.logger.info(f"[xy.ego_agent] 等待 {delay:.2f}s 后打开商品 {item_id}")
                    await asyncio.sleep(delay)

                    detail_res = await _run_ego_nodejs(
                        _build_detail_round_script(cfg.space_name, card["url"])
                    )
                    report.items_visited += 1
                    existing_ids.add(item_id)

                    if detail_res.get("loginRequired"):
                        report.status = "login_required"
                        report.message = "详情页要求登录，请先在 ego-lite 人工登录后重试"
                        return report

                    if detail_res.get("hitRisk"):
                        report.status = "risk_blocked"
                        report.risk_detected = True
                        report.risk_code = "DOM_RISK_MARKER"
                        report.message = f"详情页检测到风控提示: {detail_res['hitRisk']}"
                        return report

                    for payload in detail_res.get("captured", []):
                        res = await ingest_xianyu_payload(
                            payload,
                            source_keyword=keyword,
                            save_option=cfg.save_option,
                            persist=True,
                        )
                        if res.risk_detected:
                            report.risk_detected = True
                            report.risk_code = res.risk_code
                            report.status = "login_required" if res.status == "login_required" else "risk_blocked"
                            report.message = res.risk_reason or "接口返回风控限制信号"
                            return report
                        report.items_saved += res.items_saved
                        for iid in res.item_ids:
                            if iid not in report.item_ids:
                                report.item_ids.append(iid)

                if report.items_visited >= cfg.max_notes or page_idx >= max_pages:
                    break

                stale_pages = 0 if new_cards_found else (stale_pages + 1)
                if stale_pages >= 3:
                    break

                step_res = await _run_ego_nodejs(
                    _build_next_page_step_script(cfg.space_name, card_fetch_limit)
                )
                if step_res.get("loginRequired"):
                    report.status = "login_required"
                    report.message = "翻页触发登录拦截，请先在 ego-lite 人工登录后重试"
                    return report
                if step_res.get("hitRisk"):
                    report.status = "risk_blocked"
                    report.risk_detected = True
                    report.risk_code = "DOM_RISK_MARKER"
                    report.message = f"翻页检测到风控提示: {step_res['hitRisk']}"
                    return report
                cards = step_res.get("cards", [])

        report.message = f"采集完成：共浏览 {report.items_visited} 条商品，落盘 {report.items_saved} 条商品"
        return report
    except Exception as exc:
        utils.logger.error(f"[xy.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        try:
            await _run_ego_nodejs(_build_finish_space_script(cfg.space_name), timeout_sec=15.0)
        except Exception:
            pass
