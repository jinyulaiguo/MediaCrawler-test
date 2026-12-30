# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）Reddit 确定性采集 Agent。"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.reddit.ingest import ingest_reddit_payload
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"


@dataclass
class RedditEgoAgentConfig:
    """ego-lite Reddit 采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "reddit-ego-agent"
    save_option: Optional[str] = None
    enable_comments: bool = True
    enable_sub_comments: bool = False
    skip_existing: bool = True
    sort: str = "relevance"     # relevance | hot | top | new | comments
    time_range: str = "all"     # all | hour | day | week | month | year
    subreddit: str = ""         # optional subreddit filter


@dataclass
class RedditEgoAgentReport:
    """Reddit 采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    posts_visited: int = 0
    posts_saved: int = 0
    comments_saved: int = 0
    post_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_reddit_search_url(keyword: str, cfg: RedditEgoAgentConfig) -> str:
    params: Dict[str, str] = {
        "q": keyword.strip(),
        "type": "posts",
    }
    if cfg.sort and cfg.sort != "relevance":
        params["sort"] = cfg.sort
    if cfg.time_range and cfg.time_range != "all":
        params["t"] = cfg.time_range

    sub = (cfg.subreddit or "").strip().lstrip("r/").strip("/")
    if sub:
        params["restrict_sr"] = "1"
        return f"https://www.reddit.com/r/{urllib.parse.quote(sub)}/search/?{urllib.parse.urlencode(params)}"
    return f"https://www.reddit.com/search/?{urllib.parse.urlencode(params)}"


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
await page.goto({json.dumps(search_url)}, {{ waitUntil: "domcontentloaded" }});
await sleep(4500);

const knownSet = {known_json};
const maxScrolls = Math.min(80, Math.max(2, Math.ceil({max_items} / 15) + 4));

const extractPageState = async () => page.evaluate((ctx) => {{
  const text = (document.body ? document.body.innerText : "").toLowerCase();
  const riskMarkers = ["whoa there, pardner", "you have been blocked", "too many requests"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;
  const known = new Set(ctx.known || []);

  const seen = new Set();
  const cards = [];
  let newCount = 0;
  const anchors = Array.from(document.querySelectorAll('a[href*="/comments/"]'));
  for (const a of anchors) {{
    const href = a.getAttribute("href") || "";
    const m = href.match(/\\/r\\/([^/]+)\\/comments\\/([a-z0-9]+)/i);
    if (m && m[1] && m[2] && !seen.has(m[2])) {{
      seen.add(m[2]);
      cards.push({{
        post_id: m[2],
        subreddit: m[1],
        json_url: "https://www.reddit.com/r/" + m[1] + "/comments/" + m[2] + ".json?sort=top&limit=30"
      }});
      if (!known.has(m[2])) newCount += 1;
      if (cards.length >= ctx.limit) break;
    }}
  }}
  return {{ hitRisk, cards, newCount, scrollHeight: document.body ? document.body.scrollHeight : 0 }};
}}, {{ limit: {max_items}, known: knownSet }});

let res = await extractPageState();
if (!res.hitRisk) {{
  let staleRounds = 0;
  for (let i = 0; i < maxScrolls; i++) {{
    if (res.newCount >= {needed_new} || res.cards.length >= {max_items}) break;
    const prevCards = res.cards.length;
    const prevHeight = res.scrollHeight;
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await sleep(2200);
    res = await extractPageState();
    if (res.hitRisk) break;
    if (res.cards.length <= prevCards && res.scrollHeight <= prevHeight) {{
      staleRounds += 1;
      if (staleRounds >= 3) break;
    }} else {{
      staleRounds = 0;
    }}
  }}
}}

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_fetch_detail_script(space_name: str, json_url: str) -> str:
    return f"""
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
const res = await page.evaluate(async (url) => {{
  try {{
    const resp = await fetch(url);
    if (!resp.ok) {{
      return {{ httpStatus: resp.status }};
    }}
    const data = await resp.json();
    return {{ httpStatus: resp.status, data }};
  }} catch (e) {{
    return {{ error: String(e) }};
  }}
}}, {json.dumps(json_url)});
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


async def run_reddit_ego_agent(cfg: RedditEgoAgentConfig) -> RedditEgoAgentReport:
    """运行基于 ego-lite 的 Reddit 确定性混合采集循环。"""
    report = RedditEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.posts_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.posts_visited
            existing_ids: set[str] = set()
            effective_save = cfg.save_option or config.SAVE_DATA_OPTION
            if cfg.skip_existing and effective_save in ("jsonl", "json", "csv"):
                tok = source_keyword_var.set(keyword)
                try:
                    writer = AsyncFileWriter(platform="reddit", crawler_type="search")
                    existing_ids = writer.get_all_existing_raw_ids("contents")
                finally:
                    source_keyword_var.reset(tok)

            card_fetch_limit = max(remaining, remaining + len(existing_ids)) if cfg.skip_existing else remaining
            search_url = build_reddit_search_url(keyword, cfg)
            utils.logger.info(f"[reddit.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            search_res = await _run_ego_nodejs(
                _build_search_round_script(
                    cfg.space_name,
                    search_url,
                    card_fetch_limit,
                    existing_ids=existing_ids if cfg.skip_existing else None,
                    target_new=remaining,
                ),
                timeout_sec=300.0,
            )
            report.keywords_processed += 1

            if search_res.get("hitRisk"):
                report.status = "risk_blocked"
                report.risk_detected = True
                report.risk_code = "DOM_RISK_MARKER"
                report.message = f"搜索页检测到风控提示: {search_res['hitRisk']}"
                return report

            for card in search_res.get("cards", []):
                if report.posts_visited >= cfg.max_notes:
                    break

                post_id = card["post_id"]
                if cfg.skip_existing and post_id in existing_ids:
                    utils.logger.info(f"[reddit.ego_agent] 帖子 {post_id} 今日已采集，跳过")
                    continue

                delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                utils.logger.info(f"[reddit.ego_agent] 等待 {delay:.2f}s 后拉取帖子 {post_id}")
                await asyncio.sleep(delay)

                detail_res = await _run_ego_nodejs(
                    _build_fetch_detail_script(cfg.space_name, card["json_url"])
                )
                report.posts_visited += 1
                existing_ids.add(post_id)

                res = await ingest_reddit_payload(
                    detail_res,
                    source_keyword=keyword,
                    save_option=cfg.save_option,
                    enable_comments=cfg.enable_comments,
                    enable_sub_comments=cfg.enable_sub_comments,
                    persist=True,
                )
                if res.risk_detected:
                    report.risk_detected = True
                    report.risk_code = res.risk_code
                    report.status = "login_required" if res.status == "login_required" else "risk_blocked"
                    report.message = res.risk_reason or "接口触发风控限制"
                    return report

                report.posts_saved += res.posts_saved
                report.comments_saved += res.comments_saved
                for pid in res.post_ids:
                    if pid not in report.post_ids:
                        report.post_ids.append(pid)

        report.message = (
            f"采集完成：共浏览 {report.posts_visited} 条帖子，"
            f"落盘 {report.posts_saved} 条帖子、{report.comments_saved} 条评论"
        )
        return report
    except Exception as exc:
        utils.logger.error(f"[reddit.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        try:
            await _run_ego_nodejs(_build_finish_space_script(cfg.space_name), timeout_sec=15.0)
        except Exception:
            pass
