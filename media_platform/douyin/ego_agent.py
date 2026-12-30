# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）抖音确定性采集 Agent。"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.douyin.ingest import ingest_douyin_payload
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"

_HOOK_INSTALL_JS = """
(() => {
  if (window.__mc_dy_hook_installed) return;
  window.__mc_dy_hook_installed = true;
  window.__mc_captured = [];
  const TARGET_PATHS = [
    "/aweme/v1/web/general/search/single/",
    "/aweme/v1/web/search/item/",
    "/aweme/v1/web/aweme/detail/",
    "/aweme/v1/web/comment/list/",
    "/aweme/v1/web/comment/list/reply/"
  ];
  const matchTarget = (url) => typeof url === "string" && TARGET_PATHS.some((p) => url.includes(p));
  const pushCapture = (url, text) => {
    try {
      const data = JSON.parse(text);
      window.__mc_captured.push({ url, data });
    } catch (_) {}
  };

  const origFetch = window.fetch;
  window.fetch = async function(...args) {
    const res = await origFetch.apply(this, args);
    try {
      const reqUrl = typeof args[0] === "string" ? args[0] : (args[0]?.url || "");
      if (matchTarget(reqUrl)) {
        res.clone().text().then((t) => pushCapture(reqUrl, t)).catch(() => {});
      }
    } catch (_) {}
    return res;
  };

  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function(method, url, ...rest) {
    this.__mc_url = url;
    return origOpen.apply(this, [method, url, ...rest]);
  };
  XMLHttpRequest.prototype.send = function(...args) {
    this.addEventListener("load", function() {
      if (matchTarget(this.__mc_url) && typeof this.responseText === "string") {
        pushCapture(this.__mc_url, this.responseText);
      }
    });
    return origSend.apply(this, args);
  };
})();
"""


@dataclass
class DouyinEgoAgentConfig:
    """ego-lite 抖音采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "dy-ego-agent"
    save_option: Optional[str] = None
    enable_comments: bool = True
    enable_sub_comments: bool = False
    enable_media: bool = False
    max_comment_scrolls: int = 0
    skip_existing: bool = True
    sort_type: str = "0"
    publish_time: str = "0"
    duration: str = "all"
    search_scope: str = "all"
    content_type: str = "all"


@dataclass
class DouyinEgoAgentReport:
    """抖音采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    awemes_visited: int = 0
    awemes_saved: int = 0
    comments_saved: int = 0
    aweme_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _resolve_dy_filter_targets(cfg: Optional[DouyinEgoAgentConfig]) -> List[Dict[str, str]]:
    """Convert Douyin filter codes into ordered (group_title, label) DOM click pairs."""
    if not cfg:
        return []
    targets: List[Dict[str, str]] = []
    sort_map = {"0": "综合排序", "2": "最新发布", "1": "最多点赞"}
    time_map = {"0": "不限", "1": "一天内", "7": "一周内", "180": "半年内"}
    duration_map = {"all": "不限", "under_1m": "1分钟以下", "1_5m": "1-5分钟", "over_5m": "5分钟以上"}
    scope_map = {"all": "不限", "following": "关注的人", "viewed": "最近看过", "unviewed": "还未看过"}
    content_map = {"all": "不限", "video": "视频", "image": "图文"}

    if cfg.sort_type and cfg.sort_type != "0":
        targets.append({"group": "排序依据", "label": sort_map.get(cfg.sort_type, "综合排序")})
    if cfg.publish_time and cfg.publish_time != "0":
        targets.append({"group": "发布时间", "label": time_map.get(cfg.publish_time, "不限")})
    if cfg.duration and cfg.duration != "all":
        targets.append({"group": "视频时长", "label": duration_map.get(cfg.duration, "不限")})
    if cfg.search_scope and cfg.search_scope != "all":
        targets.append({"group": "搜索范围", "label": scope_map.get(cfg.search_scope, "不限")})
    if cfg.content_type and cfg.content_type != "all":
        targets.append({"group": "内容形式", "label": content_map.get(cfg.content_type, "不限")})
    return targets


def _build_search_round_script(
    space_name: str,
    keyword: str,
    max_notes: int,
    filter_targets: Optional[List[Dict[str, str]]] = None,
    content_type: str = "all",
) -> str:
    encoded_kw = urllib.parse.quote(keyword)
    search_url = f"https://www.douyin.com/search/{encoded_kw}"
    targets = filter_targets or []
    need_general_tab = content_type != "all"
    return f"""
const SPACE = {json.dumps(space_name)};
const SEARCH_URL = {json.dumps(search_url)};
const MAX_NOTES = {int(max_notes)};
const HOOK_JS = {json.dumps(_HOOK_INSTALL_JS)};
const FILTER_TARGETS = {json.dumps(targets, ensure_ascii=False)};
const NEED_GENERAL_TAB = {json.dumps(need_general_tab)};

const existing = (await listTaskSpaces()).find((s) => s.name === SPACE);
const task = !existing
  ? await createTaskSpace(SPACE)
  : existing.ownership === "user"
    ? await claimTaskSpace(SPACE)
    : existing.ownership === "agentDelegatedToUser"
      ? await takeOverTaskSpace(SPACE)
      : await useTaskSpace(SPACE);

const page = task.page("p1");
await page.goto(SEARCH_URL);
await page.waitForFunction(
  () => document.querySelectorAll('[data-e2e="scroll-list"] a[href*="/video/"], a[href*="/video/"]').length > 0
     || document.body.innerText.includes("滑动验证")
     || document.body.innerText.includes("安全验证")
     || document.body.innerText.includes("请完成验证"),
  undefined,
  {{ timeout: 15000 }}
).catch(() => {{}});
await page.evaluate(HOOK_JS);
await page.evaluate(() => {{ window.__mc_captured = []; }});

if (!NEED_GENERAL_TAB) {{
  // 点击「视频」Tab，触发带完整视频元数据的 /aweme/v1/web/search/item/ XHR
  await page.evaluate(() => {{
    const tabs = [...document.querySelectorAll("span, div, button")]
      .filter((el) => (el.innerText || "").trim() === "视频");
    const tab = tabs[tabs.length - 1];
    if (tab) tab.click();
  }});
  await page.waitForFunction(
    () => Array.isArray(window.__mc_captured)
       && window.__mc_captured.some((c) => c?.url?.includes("/search/item/") || c?.url?.includes("/general/search/")),
    undefined,
    {{ timeout: 8000 }}
  ).catch(() => {{}});
  await page.waitForTimeout(800);
}}

if (FILTER_TARGETS.length > 0) {{
  const opened = await page.evaluate(() => {{
    const isVisible = (el) => {{
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    }};
    const btns = [...document.querySelectorAll("button, div, span")]
      .filter((el) => (el.innerText || "").trim() === "筛选" && isVisible(el));
    const btn = btns[btns.length - 1];
    if (!btn) return false;
    btn.click();
    return true;
  }});
  if (opened) {{
    await page.waitForFunction(
      () => [...document.querySelectorAll("div, span")].some((el) => (el.innerText || "").trim() === "排序依据"),
      undefined,
      {{ timeout: 4000 }}
    ).catch(() => {{}});
    await page.waitForTimeout(300);

    for (const item of FILTER_TARGETS) {{
      await page.evaluate(() => {{ window.__mc_captured = []; }});
      await page.evaluate((target) => {{
        const headers = [...document.querySelectorAll("div, span, p")]
          .filter((el) => (el.innerText || "").trim() === target.group);
        const header = headers[headers.length - 1];
        const scopeRoot = header?.parentElement || document.body;
        const opts = [...scopeRoot.querySelectorAll("span, button, div, a")]
          .filter((el) => (el.innerText || "").trim() === target.label);
        const opt = opts[opts.length - 1];
        if (opt) opt.click();
      }}, item);
      await page.waitForTimeout(350);
    }}

    await page.waitForFunction(
      () => Array.isArray(window.__mc_captured)
         && window.__mc_captured.some((c) => c?.url?.includes("/search/item/") || c?.url?.includes("/general/search/")),
      undefined,
      {{ timeout: 6000 }}
    ).catch(() => {{}});
    await page.waitForTimeout(600);

    await page.evaluate(() => {{
      const btns = [...document.querySelectorAll("button, div, span")]
        .filter((el) => (el.innerText || "").trim() === "筛选");
      const closeBtn = btns[btns.length - 1];
      if (closeBtn) closeBtn.click();
    }});
    await page.waitForTimeout(300);
  }}
}}

const result = await page.evaluate((limit) => {{
  const text = document.body?.innerText || "";
  const loginRequired = text.includes("登录后查看更多") || !!document.querySelector("#login-pannel, .login-guide-container");
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const cards = [];
  const seen = new Set();
  const isVisible = (node) => {{
    if (!node) return false;
    const r = node.getBoundingClientRect();
    return r.width > 10 && r.height > 10;
  }};

  const links = document.querySelectorAll('[data-e2e="scroll-list"] a[href*="/video/"], a[href*="/video/"]');
  for (let i = 0; i < links.length && cards.length < limit; i++) {{
    const link = links[i];
    const href = link.getAttribute("href") || "";
    const match = href.match(/\\/video\\/(\\d+)/);
    if (!match) continue;
    const awemeId = match[1];
    if (seen.has(awemeId)) continue;
    const visual = link.querySelector("img, .videoImage") || link;
    if (!isVisible(visual) && !isVisible(link)) continue;
    seen.add(awemeId);
    visual.setAttribute("data-mc-aweme-id", awemeId);
    cards.push({{ aweme_id: awemeId, href }});
  }}

  const captured = Array.isArray(window.__mc_captured) ? window.__mc_captured.splice(0) : [];
  return {{ loginRequired, hitRisk, cards, captured }};
}}, MAX_NOTES);

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(result));
"""


def _build_scroll_search_step_script(space_name: str, max_notes: int) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
await page.evaluate(() => window.scrollBy(0, 1100));
await sleep(2000);

const result = await page.evaluate((limit) => {{
  const text = document.body?.innerText || "";
  const loginRequired = text.includes("登录后查看更多") || !!document.querySelector("#login-pannel, .login-guide-container");
  const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const cards = [];
  const seen = new Set();
  const isVisible = (node) => {{
    if (!node) return false;
    const r = node.getBoundingClientRect();
    return r.width > 10 && r.height > 10;
  }};

  const links = document.querySelectorAll('[data-e2e="scroll-list"] a[href*="/video/"], a[href*="/video/"]');
  for (let i = 0; i < links.length && cards.length < limit; i++) {{
    const link = links[i];
    const href = link.getAttribute("href") || "";
    const match = href.match(/\\/video\\/(\\d+)/);
    if (!match) continue;
    const awemeId = match[1];
    if (seen.has(awemeId)) continue;
    const visual = link.querySelector("img, .videoImage") || link;
    if (!isVisible(visual) && !isVisible(link)) continue;
    seen.add(awemeId);
    visual.setAttribute("data-mc-aweme-id", awemeId);
    cards.push({{ aweme_id: awemeId, href }});
  }}

  const captured = Array.isArray(window.__mc_captured) ? window.__mc_captured.splice(0) : [];
  return {{ loginRequired, hitRisk, cards, captured }};
}}, {int(max_notes)});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(result));
"""


def _build_detail_round_script(
    space_name: str,
    aweme_id: str,
    *,
    max_comment_scrolls: int = 0,
) -> str:
    return f"""
const SPACE = {json.dumps(space_name)};
const AWEME_ID = {json.dumps(aweme_id)};
const HOOK_JS = {json.dumps(_HOOK_INSTALL_JS)};
const MAX_COMMENT_SCROLLS = {int(max_comment_scrolls)};

const task = await useTaskSpace(SPACE);
const page = task.page("p1");
await page.evaluate(HOOK_JS);
await page.evaluate(() => {{ window.__mc_captured = []; }});

const prep = await page.evaluate((aid) => {{
  const isVisible = (el) => {{
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 10 && r.height > 10;
  }};
  const link = document.querySelector(`a[href*="/video/${{aid}}"]`);
  if (link) link.removeAttribute("target");
  const candidates = [
    document.querySelector(`[data-mc-aweme-id="${{aid}}"]`),
    link?.querySelector("img, .videoImage"),
    link,
  ];
  const target = candidates.find((el) => isVisible(el));
  if (!target) return {{ found: false }};
  target.scrollIntoView({{ behavior: "smooth", block: "center" }});
  target.setAttribute("data-mc-active", aid);
  return {{ found: true }};
}}, AWEME_ID);

if (!prep.found) {{
  console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify({{ found: false, captured: [] }}));
}} else {{
  await page.click(`[data-mc-active="${{AWEME_ID}}"]`);
  await page.waitForFunction(
    () => (Array.isArray(window.__mc_captured) && window.__mc_captured.length > 0)
       || location.href.includes("modal_id=")
       || location.pathname.includes("/video/")
       || document.body.innerText.includes("滑动验证")
       || document.body.innerText.includes("安全验证"),
    undefined,
    {{ timeout: 10000 }}
  ).catch(() => {{}});
  await page.waitForTimeout(1000);

  // 若未自动加载评论列表，尝试点击评论图标触发 /aweme/v1/web/comment/list/
  await page.evaluate(() => {{
    const commentBtn = document.querySelector('[data-e2e="feed-comment-icon"], [data-e2e="comment-icon"]');
    if (commentBtn) commentBtn.click();
  }}).catch(() => {{}});
  await page.waitForFunction(
    () => Array.isArray(window.__mc_captured) && window.__mc_captured.some((c) => c?.url?.includes("/comment/list/")),
    undefined,
    {{ timeout: 5000 }}
  ).catch(() => {{}});
  await page.waitForTimeout(600);

  for (let s = 0; s < MAX_COMMENT_SCROLLS; s++) {{
    await page.evaluate(() => {{
      const scroller = document.querySelector('[data-e2e="comment-list"], .comment-mainContent');
      if (scroller) scroller.scrollBy({{ top: 500, behavior: "smooth" }});
    }});
    await page.waitForTimeout(1000);
  }}

  const detail = await page.evaluate((aid) => {{
    const text = document.body?.innerText || "";
    const loginRequired = text.includes("登录后查看更多") || !!document.querySelector("#login-pannel, .login-guide-container");
    const riskMarkers = ["滑动验证", "安全验证", "请完成验证", "验证码", "访问过于频繁"];
    const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
    const captured = Array.isArray(window.__mc_captured) ? window.__mc_captured.splice(0) : [];
    const hasDetail = captured.some((item) => item?.url?.includes("/aweme/detail/"));
    const html = !hasDetail ? document.documentElement.outerHTML : null;
    return {{ found: true, awemeId: aid, loginRequired, hitRisk, captured, html }};
  }}, AWEME_ID);

  await page.keyboard.press("Escape").catch(() => {{}});
  await page.waitForTimeout(300);
  const onSearchPage = await page.evaluate(() => location.pathname.startsWith("/search"));
  if (!onSearchPage) {{
    await page.goBack().catch(() => {{}});
    await page.waitForFunction(
      () => document.querySelectorAll('a[href*="/video/"]').length > 0,
      undefined,
      {{ timeout: 8000 }}
    ).catch(() => {{}});
  }}
  await page.waitForTimeout(300);
  console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(detail));
}}
"""


def _build_finish_script(space_name: str) -> str:
    return f"""
const SPACE = {json.dumps(space_name)};
const existing = (await listTaskSpaces()).find((s) => s.name === SPACE);
if (existing) {{
  const task = await useTaskSpace(SPACE);
  await task.finish({{ keep: [] }});
}}
console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify({{ finished: true }}));
"""


async def _run_ego_nodejs(script: str, timeout_sec: int = 60) -> Dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        "ego-browser",
        "nodejs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(script.encode("utf-8")),
            timeout=timeout_sec,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"ego-browser nodejs 执行超时（>{timeout_sec}s）")

    stdout_text = stdout_bytes.decode("utf-8", errors="replace")
    stderr_text = stderr_bytes.decode("utf-8", errors="replace")
    combined_lines = stdout_text.splitlines() + stderr_text.splitlines()
    for line in reversed(combined_lines):
        stripped = line.strip()
        if stripped.startswith(_RESULT_PREFIX):
            return json.loads(stripped[len(_RESULT_PREFIX) :].strip())

    raise RuntimeError(
        f"ego-browser nodejs 未返回有效结果 (exit={proc.returncode}): {stderr_text or stdout_text}"
    )


async def _ingest_captured_items(
    captured: List[Dict[str, Any]],
    *,
    keyword: str,
    aweme_id: Optional[str],
    cfg: DouyinEgoAgentConfig,
    report: DouyinEgoAgentReport,
) -> bool:
    for item in captured:
        data = item.get("data")
        if not isinstance(data, dict):
            continue
        res = await ingest_douyin_payload(
            data,
            aweme_id=aweme_id,
            source_keyword=keyword,
            save_option=cfg.save_option,
            enable_comments=cfg.enable_comments,
            enable_sub_comments=cfg.enable_sub_comments,
            enable_media=cfg.enable_media,
            persist=True,
        )
        if res.risk_detected:
            report.risk_detected = True
            report.risk_code = res.risk_code
            report.status = "risk_blocked"
            report.message = res.risk_reason or "接口返回风控限制信号"
            return True

        report.awemes_saved += res.awemes_saved
        report.comments_saved += res.comments_saved
        for aid in res.aweme_ids:
            if aid not in report.aweme_ids:
                report.aweme_ids.append(aid)
    return False


async def run_douyin_ego_agent(cfg: DouyinEgoAgentConfig) -> DouyinEgoAgentReport:
    """运行基于 ego-lite 的抖音确定性混合采集循环。"""
    report = DouyinEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.awemes_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.awemes_visited
            existing_ids: set[str] = set()
            effective_save = cfg.save_option or config.SAVE_DATA_OPTION
            if cfg.skip_existing and effective_save in ("jsonl", "json", "csv"):
                tok = source_keyword_var.set(keyword)
                try:
                    writer = AsyncFileWriter(platform="douyin", crawler_type="search")
                    existing_ids = writer.get_all_existing_raw_ids("contents")
                finally:
                    source_keyword_var.reset(tok)

            card_fetch_limit = max(remaining, remaining + len(existing_ids)) if cfg.skip_existing else remaining
            utils.logger.info(f"[dy.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            filter_targets = _resolve_dy_filter_targets(cfg)
            search_res = await _run_ego_nodejs(
                _build_search_round_script(
                    cfg.space_name,
                    keyword,
                    card_fetch_limit,
                    filter_targets=filter_targets,
                    content_type=cfg.content_type,
                )
            )
            report.keywords_processed += 1

            if search_res.get("loginRequired"):
                report.status = "login_required"
                report.message = "检测到抖音未登录或弹出登录框，请先在 ego-lite 人工登录后重试"
                return report

            if search_res.get("hitRisk"):
                report.status = "risk_blocked"
                report.risk_detected = True
                report.risk_code = "DOM_RISK_MARKER"
                report.message = f"搜索页检测到风控提示: {search_res['hitRisk']}"
                return report

            if await _ingest_captured_items(
                search_res.get("captured", []),
                keyword=keyword,
                aweme_id=None,
                cfg=cfg,
                report=report,
            ):
                return report

            seen_in_search: set[str] = set()
            max_scrolls = min(150, max(6, cfg.max_notes * 2))
            stale_scrolls = 0
            cards = search_res.get("cards", [])

            for scroll_idx in range(max_scrolls + 1):
                new_cards_found = False
                for card in cards:
                    if report.awemes_visited >= cfg.max_notes:
                        break

                    aweme_id = card["aweme_id"]
                    if aweme_id in seen_in_search:
                        continue
                    seen_in_search.add(aweme_id)
                    new_cards_found = True

                    if cfg.skip_existing and aweme_id in existing_ids:
                        utils.logger.info(f"[dy.ego_agent] 视频 {aweme_id} 今日已采集，跳过点击")
                        continue

                    delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                    utils.logger.info(f"[dy.ego_agent] 等待 {delay:.2f}s 后打开视频 {aweme_id}")
                    await asyncio.sleep(delay)

                    detail_res = await _run_ego_nodejs(
                        _build_detail_round_script(
                            cfg.space_name,
                            aweme_id,
                            max_comment_scrolls=cfg.max_comment_scrolls,
                        )
                    )
                    if not detail_res.get("found"):
                        utils.logger.warning(f"[dy.ego_agent] 未找到视频卡片 {aweme_id}，跳过")
                        continue

                    report.awemes_visited += 1
                    existing_ids.add(aweme_id)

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

                    if await _ingest_captured_items(
                        detail_res.get("captured", []),
                        keyword=keyword,
                        aweme_id=aweme_id,
                        cfg=cfg,
                        report=report,
                    ):
                        return report

                if report.awemes_visited >= cfg.max_notes or scroll_idx >= max_scrolls:
                    break

                stale_scrolls = 0 if new_cards_found else (stale_scrolls + 1)
                if stale_scrolls >= 4:
                    break

                step_res = await _run_ego_nodejs(
                    _build_scroll_search_step_script(cfg.space_name, card_fetch_limit)
                )
                if step_res.get("loginRequired"):
                    report.status = "login_required"
                    report.message = "搜索滚动要求登录，请先在 ego-lite 人工登录后重试"
                    return report
                if step_res.get("hitRisk"):
                    report.status = "risk_blocked"
                    report.risk_detected = True
                    report.risk_code = "DOM_RISK_MARKER"
                    report.message = f"搜索滚动检测到风控提示: {step_res['hitRisk']}"
                    return report
                cards = step_res.get("cards", [])

                if detail_res.get("html"):
                    html_res = await ingest_douyin_payload(
                        detail_res["html"],
                        aweme_id=aweme_id,
                        source_keyword=keyword,
                        save_option=cfg.save_option,
                        enable_comments=cfg.enable_comments,
                        enable_sub_comments=cfg.enable_sub_comments,
                        enable_media=cfg.enable_media,
                        persist=True,
                    )
                    report.awemes_saved += html_res.awemes_saved
                    for aid in html_res.aweme_ids:
                        if aid not in report.aweme_ids:
                            report.aweme_ids.append(aid)

        report.message = (
            f"采集完成：共浏览 {report.awemes_visited} 条视频，"
            f"落盘 {report.awemes_saved} 条视频、{report.comments_saved} 条评论"
        )
        return report
    except Exception as exc:
        utils.logger.error(f"[dy.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        try:
            await _run_ego_nodejs(_build_finish_script(cfg.space_name), timeout_sec=15)
        except Exception:
            pass
