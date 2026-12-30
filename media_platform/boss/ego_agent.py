# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）Boss 直聘确定性采集 Agent。"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.boss.ingest import ingest_boss_payload
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"

_HOOK_JS = """
(() => {
  if (window.__mc_boss_hook_installed) return;
  window.__mc_boss_hook_installed = true;
  window.__mc_boss_details = [];
  window.__mc_boss_lists = [];
  const pushRes = (url, text) => {
    try {
      const data = JSON.parse(text);
      if (url.includes("job/detail.json")) window.__mc_boss_details.push(data);
      else if (url.includes("search/joblist.json")) window.__mc_boss_lists.push(data);
    } catch (_) {}
  };
  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function(method, url, ...rest) {
    this.__mc_url = url;
    return origOpen.apply(this, [method, url, ...rest]);
  };
  XMLHttpRequest.prototype.send = function(...args) {
    this.addEventListener("load", function() {
      const u = this.__mc_url || "";
      if ((u.includes("job/detail.json") || u.includes("search/joblist.json")) && typeof this.responseText === "string") {
        pushRes(u, this.responseText);
      }
    });
    return origSend.apply(this, args);
  };
  const origFetch = window.fetch;
  window.fetch = async function(...args) {
    const res = await origFetch.apply(this, args);
    try {
      const u = typeof args[0] === "string" ? args[0] : (args[0]?.url || "");
      if (u.includes("job/detail.json") || u.includes("search/joblist.json")) {
        res.clone().text().then((t) => pushRes(u, t)).catch(() => {});
      }
    } catch (_) {}
    return res;
  };
})();
"""


@dataclass
class BossEgoAgentConfig:
    """ego-lite Boss 直聘采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "boss-ego-agent"
    save_option: Optional[str] = None
    skip_existing: bool = True
    city: str = "100010000"       # 全国
    job_type: str = "0"           # 求职类型: 0|1901(全职)|1903(兼职)
    salary: str = "0"             # 薪资待遇: 0|402..407
    experience: str = "0"         # 工作经验: 0|101..108
    degree: str = "0"             # 学历要求: 0|202..209
    scale: str = "0"              # 公司规模: 0|301..306
    stage: str = "0"              # 融资阶段: 0|801..808


@dataclass
class BossEgoAgentReport:
    """Boss 直聘采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    jobs_visited: int = 0
    jobs_saved: int = 0
    job_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_boss_search_url(keyword: str, cfg: BossEgoAgentConfig) -> str:
    params: Dict[str, str] = {
        "query": keyword,
        "city": cfg.city or "100010000",
    }
    optional_filters = {
        "jobType": cfg.job_type,
        "salary": cfg.salary,
        "experience": cfg.experience,
        "degree": cfg.degree,
        "scale": cfg.scale,
        "stage": cfg.stage,
    }
    for k, v in optional_filters.items():
        if v and v != "0":
            params[k] = v
    return f"https://www.zhipin.com/web/geek/jobs?{urllib.parse.urlencode(params)}"


def _build_search_round_script(
    space_name: str,
    search_url: str,
    max_items: int,
    existing_ids: Optional[set[str]] = None,
    target_new: Optional[int] = None,
) -> str:
    known_json = json.dumps(sorted(existing_ids)) if existing_ids else "[]"
    needed_new = target_new if target_new is not None else max_items
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let task;
try {{
  task = await useTaskSpace({json.dumps(space_name)});
}} catch (_) {{
  task = await createTaskSpace({json.dumps(space_name)});
}}
const page = task.page("p1");
await page.cdp("Page.addScriptToEvaluateOnNewDocument", {{
  source: {json.dumps(_HOOK_JS)}
}});
await page.goto({json.dumps(search_url)}, {{ waitUntil: "domcontentloaded" }});
await sleep(4000);

const knownSet = {known_json};
const maxScrolls = Math.min(100, Math.max(2, Math.ceil({max_items} / 12) + 4));

const extractPageState = async (limit) => page.evaluate((ctx) => {{
  const text = document.body ? document.body.innerText : "";
  const url = location.href;
  const loginRequired = url.includes("/web/user/") || !!document.querySelector(".login-dialog, .sign-form");
  const riskMarkers = ["请完成安全验证", "滑动验证", "行为验证", "异常访问", "访问过于频繁"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
  const known = new Set(ctx.known || []);

  const seen = new Set();
  const cards = [];
  let newCount = 0;
  const anchors = Array.from(document.querySelectorAll('a[href*="/job_detail/"]'));
  for (const a of anchors) {{
    const href = a.getAttribute("href") || "";
    const m = href.match(/\\/job_detail\\/([A-Za-z0-9_~-]+)\\.html/);
    if (m && m[1] && !seen.has(m[1])) {{
      seen.add(m[1]);
      cards.push({{ job_id: m[1] }});
      if (!known.has(m[1])) newCount += 1;
      if (cards.length >= ctx.limit) break;
    }}
  }}
  return {{ loginRequired, hitRisk, cards, newCount, scrollHeight: document.body ? document.body.scrollHeight : 0 }};
}}, {{ limit: {max_items}, known: knownSet }});

let res = await extractPageState({max_items});
if (!res.loginRequired && !res.hitRisk) {{
  let staleRounds = 0;
  for (let i = 0; i < maxScrolls; i++) {{
    if (res.newCount >= {needed_new} || res.cards.length >= {max_items}) break;
    const prevCards = res.cards.length;
    const prevHeight = res.scrollHeight;
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await sleep(2200);
    res = await extractPageState({max_items});
    if (res.loginRequired || res.hitRisk) break;
    if (res.cards.length <= prevCards && res.scrollHeight <= prevHeight) {{
      staleRounds += 1;
      if (staleRounds >= 2) break;
    }} else {{
      staleRounds = 0;
    }}
  }}
}}

const hooked = await page.evaluate(() => ({{
  initialDetails: Array.isArray(window.__mc_boss_details) ? window.__mc_boss_details.splice(0) : [],
  listPayloads: Array.isArray(window.__mc_boss_lists) ? window.__mc_boss_lists.splice(0) : [],
}}));
res.initialDetails = hooked.initialDetails;
res.listPayloads = hooked.listPayloads;

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_click_job_script(space_name: str, job_id: str) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");

const found = await page.evaluate((jid) => {{
  window.__mc_boss_details = [];
  const a = Array.from(document.querySelectorAll('a[href*="/job_detail/"]'))
    .find((el) => (el.getAttribute("href") || "").includes(jid));
  if (!a) return false;
  a.scrollIntoView({{ block: "center" }});
  a.click();
  return true;
}}, {json.dumps(job_id)});

if (!found) {{
  console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify({{ found: false }}));
}} else {{
  await sleep(2500);
  const res = await page.evaluate(() => {{
    const text = document.body ? document.body.innerText : "";
    const riskMarkers = ["请完成安全验证", "滑动验证", "行为验证", "异常访问", "访问过于频繁"];
    const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
    const details = Array.isArray(window.__mc_boss_details) ? window.__mc_boss_details.splice(0) : [];
    return {{ found: true, hitRisk, details }};
  }});
  console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
}}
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


async def _process_detail_payloads(
    payloads: List[Dict[str, Any]],
    *,
    keyword: str,
    cfg: BossEgoAgentConfig,
    report: BossEgoAgentReport,
    existing_ids: set[str],
) -> bool:
    for payload in payloads:
        res = await ingest_boss_payload(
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
            return True
        report.jobs_saved += res.jobs_saved
        for jid in res.job_ids:
            existing_ids.add(jid)
            if jid not in report.job_ids:
                report.job_ids.append(jid)
    return False


async def run_boss_ego_agent(cfg: BossEgoAgentConfig) -> BossEgoAgentReport:
    """运行基于 ego-lite 的 Boss 直聘确定性混合采集循环。"""
    report = BossEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.jobs_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.jobs_visited
            existing_ids: set[str] = set()
            effective_save = cfg.save_option or config.SAVE_DATA_OPTION
            if cfg.skip_existing and effective_save in ("jsonl", "json", "csv"):
                tok = source_keyword_var.set(keyword)
                try:
                    writer = AsyncFileWriter(platform="boss", crawler_type="search")
                    existing_ids = writer.get_all_existing_raw_ids("contents")
                finally:
                    source_keyword_var.reset(tok)

            card_fetch_limit = max(remaining, remaining + len(existing_ids)) if cfg.skip_existing else remaining
            search_url = build_boss_search_url(keyword, cfg)
            utils.logger.info(f"[boss.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            search_res = await _run_ego_nodejs(
                _build_search_round_script(
                    cfg.space_name,
                    search_url,
                    card_fetch_limit,
                    existing_ids=existing_ids if cfg.skip_existing else None,
                    target_new=remaining,
                ),
                timeout_sec=600.0,
            )
            report.keywords_processed += 1

            if search_res.get("loginRequired"):
                report.status = "login_required"
                report.message = "检测到 Boss 直聘未登录或登录失效，请先在 ego-lite 人工登录后重试"
                return report

            if search_res.get("hitRisk"):
                report.status = "risk_blocked"
                report.risk_detected = True
                report.risk_code = "DOM_RISK_MARKER"
                report.message = f"搜索页检测到风控提示: {search_res['hitRisk']}"
                return report

            # 校验列表响应风控
            for lp in search_res.get("listPayloads", []):
                lres = await ingest_boss_payload(lp, persist=False)
                if lres.risk_detected:
                    report.risk_detected = True
                    report.risk_code = lres.risk_code
                    report.status = "login_required" if lres.status == "login_required" else "risk_blocked"
                    report.message = lres.risk_reason or "列表接口触发风控"
                    return report

            # 处理首屏默认右侧加载的第 1 条职位详情
            for dp in search_res.get("initialDetails", []):
                jid = str(((dp.get("zpData") or {}).get("jobInfo") or {}).get("encryptId") or "").strip()
                if jid and cfg.skip_existing and jid in existing_ids:
                    continue
                if report.jobs_visited >= cfg.max_notes:
                    break
                if await _process_detail_payloads(
                    [dp], keyword=keyword, cfg=cfg, report=report, existing_ids=existing_ids
                ):
                    return report
                if jid:
                    report.jobs_visited += 1

            for card in search_res.get("cards", []):
                if report.jobs_visited >= cfg.max_notes:
                    break

                job_id = card["job_id"]
                if (cfg.skip_existing and job_id in existing_ids) or job_id in report.job_ids:
                    continue

                delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                utils.logger.info(f"[boss.ego_agent] 等待 {delay:.2f}s 后打开职位 {job_id}")
                await asyncio.sleep(delay)

                detail_res = await _run_ego_nodejs(_build_click_job_script(cfg.space_name, job_id))
                if not detail_res.get("found"):
                    utils.logger.warning(f"[boss.ego_agent] 未找到职位卡片 {job_id}，跳过")
                    continue

                report.jobs_visited += 1
                existing_ids.add(job_id)

                if detail_res.get("hitRisk"):
                    report.status = "risk_blocked"
                    report.risk_detected = True
                    report.risk_code = "DOM_RISK_MARKER"
                    report.message = f"详情页检测到风控提示: {detail_res['hitRisk']}"
                    return report

                if await _process_detail_payloads(
                    detail_res.get("details", []),
                    keyword=keyword,
                    cfg=cfg,
                    report=report,
                    existing_ids=existing_ids,
                ):
                    return report

        report.message = f"采集完成：共浏览 {report.jobs_visited} 条职位，落盘 {report.jobs_saved} 条职位"
        return report
    except Exception as exc:
        utils.logger.error(f"[boss.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        try:
            await _run_ego_nodejs(_build_finish_space_script(cfg.space_name), timeout_sec=15.0)
        except Exception:
            pass
