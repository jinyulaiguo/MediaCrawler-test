# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）小红书确定性采集 Agent。

通过循环驱动 `ego-browser nodejs` 在人工已登录的浏览器中执行搜索与详情浏览，
在页面侧捕获搜索/Feed/评论 XHR 响应与 HTML，并实时投递给 ingest_xhs_payload 解析落盘。
"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.xhs.ingest import ingest_xhs_payload
from tools import utils

_RESULT_PREFIX = "__MC_RESULT__:"

# 在页面内注入只读 XHR/Fetch 响应缓冲器，不修改任何请求头与参数
_HOOK_INSTALL_JS = """
(() => {
  if (window.__mc_hook_installed) return;
  window.__mc_hook_installed = true;
  window.__mc_captured = [];
  const TARGET_PATHS = [
    "/api/sns/web/v1/search/notes",
    "/api/sns/web/v1/feed",
    "/api/sns/web/v2/comment/page",
    "/api/sns/web/v2/comment/sub/page"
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
class XhsEgoAgentConfig:
    """ego-lite 小红书采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "xhs-ego-agent"
    save_option: Optional[str] = None
    enable_comments: bool = True
    enable_sub_comments: bool = True
    enable_media: bool = False
    max_comment_scrolls: int = 0


@dataclass
class XhsEgoAgentReport:
    """采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    notes_visited: int = 0
    notes_saved: int = 0
    comments_saved: int = 0
    note_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _build_search_round_script(space_name: str, keyword: str, max_notes: int) -> str:
    """构造第一轮脚本：打开搜索页、检查登录/风控、注入捕获器并返回可见卡片列表。"""
    encoded_kw = urllib.parse.quote(keyword)
    search_url = f"https://www.xiaohongshu.com/search_result?keyword={encoded_kw}&source=web_search_result_notes"
    return f"""
const SPACE = {json.dumps(space_name)};
const SEARCH_URL = {json.dumps(search_url)};
const MAX_NOTES = {int(max_notes)};
const HOOK_JS = {json.dumps(_HOOK_INSTALL_JS)};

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
await page.evaluate(HOOK_JS);
await page.waitForFunction(
  () => document.querySelectorAll('section.note-item img, section.note-item a.cover').length > 0
     || document.body.innerText.includes("登录后查看更多")
     || document.body.innerText.includes("安全限制")
     || document.body.innerText.includes("滑动验证"),
  undefined,
  {{ timeout: 12000 }}
).catch(() => {{}});

const result = await page.evaluate((limit) => {{
  const text = document.body?.innerText || "";
  const loginRequired = text.includes("登录后查看更多") || !!document.querySelector(".login-container, .login-modal");
  const riskMarkers = ["安全限制", "访问频次", "滑动验证", "验证码"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const cards = [];
  const seen = new Set();
  const isVisible = (node) => {{
    if (!node) return false;
    const r = node.getBoundingClientRect();
    return r.width > 5 && r.height > 5;
  }};
  const items = document.querySelectorAll("section.note-item");
  for (let i = 0; i < items.length && cards.length < limit; i++) {{
    const cardEl = items[i];
    const link = cardEl.querySelector('a.cover, a[href*="/explore/"]');
    const href = link?.getAttribute("href") || "";
    const match = href.match(/\\/explore\\/([a-zA-Z0-9]+)/);
    if (!match) continue;
    const noteId = match[1];
    if (seen.has(noteId)) continue;

    const img = cardEl.querySelector("img");
    const clickTarget = isVisible(img) ? img : (isVisible(link) ? link : (isVisible(cardEl) ? cardEl : null));
    if (!clickTarget) continue;

    let xsecToken = "";
    try {{
      xsecToken = new URL(href, location.origin).searchParams.get("xsec_token") || "";
    }} catch (_) {{}}

    seen.add(noteId);
    clickTarget.setAttribute("data-mc-note-id", noteId);
    cards.push({{ note_id: noteId, href, xsec_token: xsecToken }});
  }}

  const captured = Array.isArray(window.__mc_captured) ? window.__mc_captured.splice(0) : [];
  return {{ loginRequired, hitRisk, cards, captured }};
}}, MAX_NOTES);

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(result));
"""


def _build_detail_round_script(
    space_name: str,
    note_id: str,
    *,
    max_comment_scrolls: int = 0,
    expand_sub_comments: bool = True,
) -> str:
    """构造单条笔记点击脚本：滚入视野、点击打开详情、可选滚动加载更多评论并关闭浮层。"""
    return f"""
const SPACE = {json.dumps(space_name)};
const NOTE_ID = {json.dumps(note_id)};
const HOOK_JS = {json.dumps(_HOOK_INSTALL_JS)};
const MAX_COMMENT_SCROLLS = {int(max_comment_scrolls)};
const EXPAND_SUB = {json.dumps(bool(expand_sub_comments))};

const task = await useTaskSpace(SPACE);
const page = task.page("p1");
await page.evaluate(HOOK_JS);
await page.evaluate(() => {{ window.__mc_captured = []; }});

const prep = await page.evaluate((nid) => {{
  const isVisible = (el) => {{
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 10 && r.height > 10;
  }};
  const candidates = [
    document.querySelector(`[data-mc-note-id="${{nid}}"]`),
    ...document.querySelectorAll(`a[href*="/explore/${{nid}}"]`),
  ];
  let target = candidates.find((el) => isVisible(el));
  if (!target) return {{ found: false }};

  target.scrollIntoView({{ behavior: "smooth", block: "center" }});
  target.setAttribute("data-mc-active", nid);
  return {{ found: true }};
}}, NOTE_ID);

if (!prep.found) {{
  console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify({{ found: false, captured: [] }}));
}} else {{
  await page.click(`[data-mc-active="${{NOTE_ID}}"]`);
  await page.waitForFunction(
    () => (Array.isArray(window.__mc_captured) && window.__mc_captured.length > 0)
       || !!document.querySelector("#noteContainer, .note-detail-mask, .note-container")
       || document.body.innerText.includes("安全限制")
       || document.body.innerText.includes("滑动验证"),
    undefined,
    {{ timeout: 10000 }}
  ).catch(() => {{}});

  // 短暂等待同批评论请求落入缓冲器
  await page.waitForTimeout(800);

  for (let s = 0; s < MAX_COMMENT_SCROLLS; s++) {{
    await page.evaluate((expandSub) => {{
      const scroller = document.querySelector(".note-scroller, .comments-container, .interaction-container");
      if (scroller) {{
        scroller.scrollBy({{ top: 600 + Math.floor(Math.random() * 350), behavior: "smooth" }});
      }} else {{
        window.scrollBy({{ top: 600, behavior: "smooth" }});
      }}
      if (expandSub) {{
        const btns = [...document.querySelectorAll(".show-more")].slice(0, 2);
        btns.forEach((b) => b.click());
      }}
    }}, EXPAND_SUB);
    await page.waitForTimeout(1000 + Math.floor(Math.random() * 500));
  }}

  const detail = await page.evaluate((nid) => {{
    const text = document.body?.innerText || "";
    const loginRequired = text.includes("登录后查看更多") || !!document.querySelector(".login-container, .login-modal");
    const riskMarkers = ["安全限制", "访问频次", "滑动验证", "验证码"];
    const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
    const captured = Array.isArray(window.__mc_captured) ? window.__mc_captured.splice(0) : [];
    const hasFeed = captured.some((item) => item?.url?.includes("/v1/feed"));
    const html = (!hasFeed && window.__INITIAL_STATE__) ? document.documentElement.outerHTML : null;
    return {{ found: true, noteId: nid, loginRequired, hitRisk, captured, html }};
  }}, NOTE_ID);

  // 关闭详情弹窗回到搜索流并等待动画退去
  await page.keyboard.press("Escape").catch(() => {{}});
  await page.waitForTimeout(400);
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
    """执行一段 ego-browser nodejs 脚本并解析 __MC_RESULT__ 输出。"""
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

    for line in reversed((stdout_text + "\n" + stderr_text).splitlines()):
        stripped = line.strip()
        if stripped.startswith(_RESULT_PREFIX):
            raw_json = stripped[len(_RESULT_PREFIX) :].strip()
            return json.loads(raw_json)

    raise RuntimeError(
        f"ego-browser nodejs 未返回有效结果 (exit={proc.returncode}): {stderr_text or stdout_text}"
    )


async def _ingest_captured_items(
    captured: List[Dict[str, Any]],
    *,
    keyword: str,
    note_id: Optional[str],
    xsec_token: Optional[str] = None,
    cfg: XhsEgoAgentConfig,
    report: XhsEgoAgentReport,
) -> bool:
    """将捕获到的 XHR 响应逐条送入 ingest_xhs_payload；若命中风控则返回 True。"""
    for item in captured:
        data = item.get("data")
        if not isinstance(data, dict):
            continue
        res = await ingest_xhs_payload(
            data,
            note_id=note_id,
            xsec_token=xsec_token,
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

        report.notes_saved += res.notes_saved
        report.comments_saved += res.comments_saved
        for nid in res.note_ids:
            if nid not in report.note_ids:
                report.note_ids.append(nid)
    return False


async def run_xhs_ego_agent(cfg: XhsEgoAgentConfig) -> XhsEgoAgentReport:
    """运行基于 ego-lite 的小红书确定性混合采集循环。"""
    report = XhsEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.notes_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.notes_visited
            utils.logger.info(f"[xhs.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            search_res = await _run_ego_nodejs(
                _build_search_round_script(cfg.space_name, keyword, remaining)
            )
            report.keywords_processed += 1

            if search_res.get("loginRequired"):
                report.status = "login_required"
                report.message = "检测到小红书未登录或弹出登录框，请先在 ego-lite 人工登录后重试"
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
                note_id=None,
                cfg=cfg,
                report=report,
            ):
                return report

            cards = search_res.get("cards", [])
            for card in cards:
                if report.notes_visited >= cfg.max_notes:
                    break

                note_id = card["note_id"]
                card_xsec_token = card.get("xsec_token") or None
                delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                utils.logger.info(f"[xhs.ego_agent] 等待 {delay:.2f}s 后打开笔记 {note_id}")
                await asyncio.sleep(delay)

                detail_res = await _run_ego_nodejs(
                    _build_detail_round_script(
                        cfg.space_name,
                        note_id,
                        max_comment_scrolls=cfg.max_comment_scrolls,
                        expand_sub_comments=cfg.enable_sub_comments,
                    )
                )
                if not detail_res.get("found"):
                    utils.logger.warning(f"[xhs.ego_agent] 未找到卡片元素 {note_id}，跳过")
                    continue

                report.notes_visited += 1

                if detail_res.get("loginRequired"):
                    report.status = "login_required"
                    report.message = "打开详情时触发登录拦截，已立即中止"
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
                    note_id=note_id,
                    xsec_token=card_xsec_token,
                    cfg=cfg,
                    report=report,
                ):
                    return report

                html = detail_res.get("html")
                if html:
                    html_res = await ingest_xhs_payload(
                        html,
                        payload_type="note_html",
                        note_id=note_id,
                        xsec_token=card_xsec_token,
                        source_keyword=keyword,
                        save_option=cfg.save_option,
                        enable_comments=cfg.enable_comments,
                        enable_sub_comments=cfg.enable_sub_comments,
                        enable_media=cfg.enable_media,
                        persist=True,
                    )
                    if html_res.risk_detected:
                        report.status = "risk_blocked"
                        report.risk_detected = True
                        report.risk_code = html_res.risk_code
                        report.message = html_res.risk_reason or "详情页 HTML 触发风控检测"
                        return report
                    report.notes_saved += html_res.notes_saved
                    for nid in html_res.note_ids:
                        if nid not in report.note_ids:
                            report.note_ids.append(nid)

        report.message = (
            f"采集完成：共浏览 {report.notes_visited} 条笔记，"
            f"落盘 {report.notes_saved} 条笔记、{report.comments_saved} 条评论"
        )
        return report
    except Exception as exc:
        utils.logger.error(f"[xhs.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        # 仅在正常完成时收尾 TaskSpace；遇到风控/未登录时保留现场方便人工排查
        if report.status == "completed":
            try:
                await _run_ego_nodejs(_build_finish_script(cfg.space_name))
            except Exception as exc:
                utils.logger.warning(f"[xhs.ego_agent] 清理 TaskSpace 失败: {exc}")
