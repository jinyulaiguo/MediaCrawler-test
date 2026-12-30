# -*- coding: utf-8 -*-
"""内置 ego-lite（ego-browser）X (Twitter) 确定性采集 Agent。"""

import asyncio
import json
import random
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import config
from media_platform.x.ingest import ingest_x_payload
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"

_ARTICLE_EXTRACT_FN = """
(art, fallbackTweetId) => {
  const links = Array.from(art.querySelectorAll('a[href*="/status/"]'))
    .map((a) => a.getAttribute("href") || "");
  let tweetId = "";
  let handle = "";
  let tweetUrl = "";
  for (const href of links) {
    const m = href.match(/^\\/([^/]+)\\/status\\/(\\d+)$/);
    if (m) {
      handle = m[1];
      tweetId = m[2];
      tweetUrl = "https://x.com" + href;
      break;
    }
  }
  if (!tweetId) {
    for (const href of links) {
      const m = href.match(/\\/([^/]+)\\/status\\/(\\d+)/);
      if (m) {
        handle = m[1];
        tweetId = m[2];
        tweetUrl = "https://x.com/" + handle + "/status/" + tweetId;
        break;
      }
    }
  }
  if (!tweetId && fallbackTweetId) tweetId = fallbackTweetId;

  const parseMetric = (regex) => {
    const btns = Array.from(art.querySelectorAll("[aria-label]"));
    for (const b of btns) {
      const label = b.getAttribute("aria-label") || "";
      const m = label.match(regex);
      if (m) return parseInt(m[1].replace(/,/g, ""), 10) || 0;
    }
    return 0;
  };

  const replyCount = parseMetric(/([\\d,]+)\\s+Repl/i);
  const repostCount = parseMetric(/([\\d,]+)\\s+repost/i);
  const likeCount = parseMetric(/([\\d,]+)\\s+Like/i);
  const images = Array.from(art.querySelectorAll('img[src*="pbs.twimg.com/media"]')).map((i) => i.src);

  const lines = (art.innerText || "").split("\\n").map((s) => s.trim()).filter(Boolean);
  let authorName = lines[0] || "";
  let authorHandle = "";
  let bodyStart = 1;
  if (lines[1] && lines[1].startsWith("@")) {
    authorHandle = lines[1];
    bodyStart = 2;
  } else if (handle) {
    authorHandle = "@" + handle;
  }

  let publishTime = "";
  const bodyLines = [];
  for (let i = bodyStart; i < lines.length; i++) {
    const ln = lines[i];
    if (ln === "·" || ln === "Views") continue;
    if (/^\\d{1,2}:\\d{2}\\s+(AM|PM)\\s+·/.test(ln) || /^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\\s+\\d{1,2}(,\\s+\\d{4})?$/.test(ln) || /^\\d+[smhd]$/.test(ln)) {
      if (!publishTime) publishTime = ln;
      continue;
    }
    if (/^[\\d.,]+[KMB]?$/.test(ln) && i >= lines.length - 5) continue;
    bodyLines.push(ln);
  }

  return {
    tweet_id: tweetId,
    author_name: authorName,
    author_handle: authorHandle,
    text: bodyLines.join("\\n"),
    publish_time: publishTime,
    reply_count: replyCount,
    repost_count: repostCount,
    like_count: likeCount,
    images,
    tweet_url: tweetUrl,
  };
}
"""


@dataclass
class XEgoAgentConfig:
    """ego-lite X (Twitter) 采集任务配置。"""

    keywords: List[str]
    max_notes: int = 5
    min_delay_sec: float = 3.0
    max_delay_sec: float = 8.0
    space_name: str = "x-ego-agent"
    save_option: Optional[str] = None
    enable_comments: bool = True
    max_comment_scrolls: int = 1
    skip_existing: bool = True
    sort_tab: str = "top"       # top | live | image | video
    lang: str = "all"           # all | zh | en | ja
    min_faves: int = 0
    min_retweets: int = 0
    since: str = ""             # YYYY-MM-DD
    until: str = ""             # YYYY-MM-DD


@dataclass
class XEgoAgentReport:
    """X 采集任务执行汇总报告。"""

    status: str  # "completed" | "login_required" | "risk_blocked" | "error"
    keywords_processed: int = 0
    tweets_visited: int = 0
    tweets_saved: int = 0
    replies_saved: int = 0
    tweet_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    risk_code: Optional[str] = None
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_x_search_url(keyword: str, cfg: XEgoAgentConfig) -> str:
    query_parts = [keyword.strip()]
    if cfg.lang and cfg.lang != "all":
        query_parts.append(f"lang:{cfg.lang}")
    if cfg.min_faves and cfg.min_faves > 0:
        query_parts.append(f"min_faves:{cfg.min_faves}")
    if cfg.min_retweets and cfg.min_retweets > 0:
        query_parts.append(f"min_retweets:{cfg.min_retweets}")
    if cfg.since and cfg.since.strip():
        query_parts.append(f"since:{cfg.since.strip()}")
    if cfg.until and cfg.until.strip():
        query_parts.append(f"until:{cfg.until.strip()}")

    params: Dict[str, str] = {
        "q": " ".join(query_parts),
        "src": "typed_query",
    }
    if cfg.sort_tab in ("live", "image", "video"):
        params["f"] = cfg.sort_tab
    return f"https://x.com/search?{urllib.parse.urlencode(params)}"


def _build_search_round_script(space_name: str, search_url: str, max_items: int) -> str:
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
await sleep(5000);

const res = await page.evaluate((limit) => {{
  const text = document.body ? document.body.innerText : "";
  const url = location.href;
  const loginRequired = url.includes("/login") || url.includes("/i/flow/login") || !!document.querySelector('[data-testid="loginButton"]');
  const riskMarkers = ["Rate limit exceeded", "Verify your identity", "Something went wrong", "Account suspended"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const seen = new Set();
  const cards = [];
  const anchors = Array.from(document.querySelectorAll('a[href*="/status/"]'));
  for (const a of anchors) {{
    const href = a.getAttribute("href") || "";
    const m = href.match(/^\\/([^/]+)\\/status\\/(\\d+)$/);
    if (m && m[2] && !seen.has(m[2])) {{
      seen.add(m[2]);
      cards.push({{ tweet_id: m[2], url: "https://x.com" + href }});
      if (cards.length >= limit) break;
    }}
  }}
  return {{ loginRequired, hitRisk, cards }};
}}, {max_items});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_scroll_search_step_script(space_name: str, max_items: int) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
await page.evaluate(() => window.scrollBy(0, 1100));
await sleep(1800);

const res = await page.evaluate((limit) => {{
  const text = document.body ? document.body.innerText : "";
  const url = location.href;
  const loginRequired = url.includes("/login") || url.includes("/i/flow/login") || !!document.querySelector('[data-testid="loginButton"]');
  const riskMarkers = ["Rate limit exceeded", "Verify your identity", "Something went wrong", "Account suspended"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const seen = new Set();
  const cards = [];
  const anchors = Array.from(document.querySelectorAll('a[href*="/status/"]'));
  for (const a of anchors) {{
    const href = a.getAttribute("href") || "";
    const m = href.match(/^\\/([^/]+)\\/status\\/(\\d+)$/);
    if (m && m[2] && !seen.has(m[2])) {{
      seen.add(m[2]);
      cards.push({{ tweet_id: m[2], url: "https://x.com" + href }});
      if (cards.length >= limit) break;
    }}
  }}
  return {{ loginRequired, hitRisk, cards, scrollY: window.scrollY }};
}}, {max_items});

console.log({json.dumps(_RESULT_PREFIX)} + JSON.stringify(res));
"""


def _build_detail_round_script(
    space_name: str,
    tweet_url: str,
    tweet_id: str,
    enable_comments: bool,
    max_comment_scrolls: int,
) -> str:
    return f"""
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const task = await useTaskSpace({json.dumps(space_name)});
const detailPage = await task.newPage();

await detailPage.goto({json.dumps(tweet_url)}, {{ waitUntil: "domcontentloaded" }});
await sleep(4500);

if ({json.dumps(enable_comments)}) {{
  for (let s = 0; s < {max_comment_scrolls}; s++) {{
    await detailPage.evaluate(() => window.scrollBy(0, 900));
    await sleep(1500);
  }}
}}

const res = await detailPage.evaluate(({{ targetId, withReplies }}) => {{
  const text = document.body ? document.body.innerText : "";
  const url = location.href;
  const loginRequired = url.includes("/login") || url.includes("/i/flow/login");
  const riskMarkers = ["Rate limit exceeded", "Verify your identity", "Something went wrong", "Account suspended"];
  const hitRisk = riskMarkers.find((m) => text.includes(m)) || null;

  const extractFn = {_ARTICLE_EXTRACT_FN};
  const articles = Array.from(document.querySelectorAll("article"));
  if (articles.length === 0) {{
    return {{ loginRequired, hitRisk, tweet: null, replies: [] }};
  }}
  const tweet = extractFn(articles[0], targetId);
  const replies = withReplies
    ? articles.slice(1).map((a) => extractFn(a, "")).filter((r) => r.tweet_id && r.tweet_id !== tweet.tweet_id)
    : [];
  return {{ loginRequired, hitRisk, tweet, replies }};
}}, {{ targetId: {json.dumps(tweet_id)}, withReplies: {json.dumps(enable_comments)} }});

await detailPage.close();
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


async def run_x_ego_agent(cfg: XEgoAgentConfig) -> XEgoAgentReport:
    """运行基于 ego-lite 的 X (Twitter) 确定性混合采集循环。"""
    report = XEgoAgentReport(status="completed")
    if not cfg.keywords:
        report.status = "error"
        report.message = "至少需要提供一个搜索关键词"
        return report

    try:
        for keyword in cfg.keywords:
            if report.tweets_visited >= cfg.max_notes:
                break

            remaining = cfg.max_notes - report.tweets_visited
            existing_ids: set[str] = set()
            effective_save = cfg.save_option or config.SAVE_DATA_OPTION
            if cfg.skip_existing and effective_save in ("jsonl", "json", "csv"):
                tok = source_keyword_var.set(keyword)
                try:
                    writer = AsyncFileWriter(platform="x", crawler_type="search")
                    existing_ids = writer.get_all_existing_raw_ids("contents")
                finally:
                    source_keyword_var.reset(tok)

            card_fetch_limit = max(remaining, remaining + len(existing_ids)) if cfg.skip_existing else remaining
            search_url = build_x_search_url(keyword, cfg)
            utils.logger.info(f"[x.ego_agent] 开始检索关键词: {keyword}, 剩余目标条数: {remaining}")
            search_res = await _run_ego_nodejs(
                _build_search_round_script(cfg.space_name, search_url, card_fetch_limit)
            )
            report.keywords_processed += 1

            if search_res.get("loginRequired"):
                report.status = "login_required"
                report.message = "检测到 X 未登录或登录失效，请先在 ego-lite 人工登录后重试"
                return report

            if search_res.get("hitRisk"):
                report.status = "risk_blocked"
                report.risk_detected = True
                report.risk_code = "DOM_RISK_MARKER"
                report.message = f"搜索页检测到风控提示: {search_res['hitRisk']}"
                return report

            seen_in_search: set[str] = set()
            max_scrolls = min(150, max(6, cfg.max_notes * 2))
            stale_scrolls = 0
            current_cards = search_res.get("cards", [])

            for scroll_idx in range(max_scrolls + 1):
                new_cards_found = False
                for card in current_cards:
                    if report.tweets_visited >= cfg.max_notes:
                        break

                    tweet_id = card["tweet_id"]
                    if tweet_id in seen_in_search:
                        continue
                    seen_in_search.add(tweet_id)
                    new_cards_found = True

                    if cfg.skip_existing and tweet_id in existing_ids:
                        utils.logger.info(f"[x.ego_agent] 推文 {tweet_id} 今日已采集，跳过")
                        continue

                    delay = random.uniform(cfg.min_delay_sec, cfg.max_delay_sec)
                    utils.logger.info(f"[x.ego_agent] 等待 {delay:.2f}s 后打开推文 {tweet_id}")
                    await asyncio.sleep(delay)

                    detail_res = await _run_ego_nodejs(
                        _build_detail_round_script(
                            cfg.space_name,
                            card["url"],
                            tweet_id,
                            enable_comments=cfg.enable_comments,
                            max_comment_scrolls=cfg.max_comment_scrolls,
                        )
                    )
                    report.tweets_visited += 1
                    existing_ids.add(tweet_id)

                    res = await ingest_x_payload(
                        detail_res,
                        source_keyword=keyword,
                        save_option=cfg.save_option,
                        enable_comments=cfg.enable_comments,
                        persist=True,
                    )
                    if res.risk_detected:
                        report.risk_detected = True
                        report.risk_code = res.risk_code
                        report.status = "login_required" if res.status == "login_required" else "risk_blocked"
                        report.message = res.risk_reason or "详情页触发风控限制"
                        return report

                    report.tweets_saved += res.tweets_saved
                    report.replies_saved += res.replies_saved
                    for tid in res.tweet_ids:
                        if tid not in report.tweet_ids:
                            report.tweet_ids.append(tid)

                if report.tweets_visited >= cfg.max_notes or scroll_idx >= max_scrolls:
                    break

                stale_scrolls = 0 if new_cards_found else (stale_scrolls + 1)
                if stale_scrolls >= 4:
                    break

                step_res = await _run_ego_nodejs(
                    _build_scroll_search_step_script(cfg.space_name, card_fetch_limit)
                )
                if step_res.get("loginRequired"):
                    report.status = "login_required"
                    report.message = "检测到 X 未登录或登录失效"
                    return report
                if step_res.get("hitRisk"):
                    report.status = "risk_blocked"
                    report.risk_detected = True
                    report.risk_code = "DOM_RISK_MARKER"
                    report.message = f"搜索滚动检测到风控提示: {step_res['hitRisk']}"
                    return report
                current_cards = step_res.get("cards", [])

        report.message = (
            f"采集完成：共浏览 {report.tweets_visited} 条推文，"
            f"落盘 {report.tweets_saved} 条推文、{report.replies_saved} 条回复"
        )
        return report
    except Exception as exc:
        utils.logger.error(f"[x.ego_agent] 执行异常: {exc}")
        report.status = "error"
        report.message = str(exc)
        return report
    finally:
        try:
            await _run_ego_nodejs(_build_finish_space_script(cfg.space_name), timeout_sec=15.0)
        except Exception:
            pass
