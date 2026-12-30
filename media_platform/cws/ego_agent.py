# -*- coding: utf-8 -*-
"""Chrome Web Store 混合采集器：基于 ego-lite 浏览器提取扩展差评并降噪落盘。"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Dict, List, Optional, Set
from urllib.parse import quote

import config
from store import cws as cws_store
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import crawler_type_var, source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"
_EXT_ID_RE = re.compile(r"\b([a-p]{32})\b")

_RATING_FILTER_MAP: Dict[str, Set[int]] = {
    "1_3": {1, 2, 3},
    "1_2": {1, 2},
    "1": {1},
    "all": {1, 2, 3, 4, 5},
}


@dataclass
class CwsEgoAgentConfig:
    mode: str = "search"  # "search" | "detail"
    keywords: List[str] = field(default_factory=list)
    specified_ids: List[str] = field(default_factory=list)
    lang: str = "en"
    rating_filter: str = "1_3"
    sort_by: str = "recent"  # "recent" | "mosthelpful"
    min_content_len: int = 10
    max_apps_per_keyword: int = 3
    max_notes: int = 30
    max_load_more: int = 6
    min_delay_sec: float = 1.5
    max_delay_sec: float = 3.5
    space_name: str = "cws-ego-agent"
    save_option: str = "jsonl"


@dataclass
class CwsEgoAgentReport:
    status: str
    keywords_processed: int = 0
    apps_processed: int = 0
    reviews_saved: int = 0
    skipped_existing: int = 0
    skipped_filtered: int = 0
    review_ids: List[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_extension_id(raw: str) -> str:
    """Extract 32-char Chrome Web Store extension ID from URL or raw ID."""
    m = _EXT_ID_RE.search((raw or "").strip())
    return m.group(1) if m else ""


def parse_rating_set(rating_filter: str) -> Set[int]:
    return _RATING_FILTER_MAP.get((rating_filter or "1_3").strip().lower(), {1, 2, 3})


async def _run_ego_nodejs(script: str, timeout_sec: int = 600) -> Dict[str, Any]:
    proc = await asyncio.create_subprocess_exec(
        "ego-browser",
        "nodejs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(script.encode("utf-8")),
            timeout=timeout_sec,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError(f"ego-browser nodejs timed out after {timeout_sec}s")

    stdout = stdout_b.decode("utf-8", errors="replace")
    stderr = stderr_b.decode("utf-8", errors="replace")
    combined = "\n".join([stdout, stderr])
    for line in reversed(combined.splitlines()):
        idx = line.find(_RESULT_PREFIX)
        if idx != -1:
            return json.loads(line[idx + len(_RESULT_PREFIX):].strip())

    raise RuntimeError(
        f"ego-browser did not return result (rc={proc.returncode}): {combined[-600:]}"
    )


def _build_collect_script(
    space_name: str,
    mode: str,
    keywords: List[str],
    ext_ids: List[str],
    lang: str,
    sort_by: str,
    max_apps: int,
    max_load_more: int,
    target_reviews_per_app: int,
    min_delay_sec: float = 1.5,
    max_delay_sec: float = 3.5,
) -> str:
    payload = json.dumps(
        {
            "spaceName": space_name,
            "mode": mode,
            "keywords": keywords,
            "extIds": ext_ids,
            "lang": lang,
            "sortBy": sort_by,
            "maxApps": max_apps,
            "maxLoadMore": max_load_more,
            "targetReviews": target_reviews_per_app,
            "minDelayMs": int(max(0.2, min_delay_sec) * 1000),
            "maxDelayMs": int(max(min_delay_sec, max_delay_sec, 0.3) * 1000),
        },
        ensure_ascii=False,
    )
    return f"""
const cfg = {payload};
const task = await createTaskSpace(cfg.spaceName);
const page = task.page("p1");
const randWait = () => page.waitForTimeout(
  Math.floor(cfg.minDelayMs + Math.random() * Math.max(0, cfg.maxDelayMs - cfg.minDelayMs))
);

async function extractExtReviews(extId, sourceKey) {{
  const url = `https://chromewebstore.google.com/detail/${{extId}}/reviews?hl=${{encodeURIComponent(cfg.lang || "en")}}`;
  await page.goto(url);
  await page.waitForTimeout(2800);

  if (cfg.sortBy === "mosthelpful") {{
    await page.evaluate(() => {{
      const sortBtn = Array.from(document.querySelectorAll('button, [role="button"]'))
        .find(el => /sort by/i.test(el.innerText || el.getAttribute("aria-label") || ""));
      if (sortBtn) sortBtn.click();
    }});
    await page.waitForTimeout(800);
    await page.evaluate(() => {{
      const opt = Array.from(document.querySelectorAll('[role="menuitem"], [role="option"], li, button'))
        .find(el => /most helpful/i.test((el.innerText || "").trim()));
      if (opt) opt.click();
    }});
    await page.waitForTimeout(1800);
  }}

  for (let i = 0; i < cfg.maxLoadMore; i++) {{
    const count = await page.evaluate(() => document.querySelectorAll('[aria-label="Review options"]').length / 2);
    if (count >= cfg.targetReviews) break;
    const clicked = await page.evaluate(() => {{
      const btn = Array.from(document.querySelectorAll("button"))
        .find(b => /load more/i.test((b.innerText || "").trim()) && !b.disabled);
      if (!btn) return false;
      btn.scrollIntoView({{ block: "center" }});
      btn.click();
      return true;
    }});
    if (!clicked) break;
    await randWait();
  }}

  return await page.evaluate((id, sKey, pageUrl) => {{
    const title = (document.querySelector("h1")?.innerText || document.title || "").trim();
    const avgLabel = document.querySelector('[aria-label*="Average rating"]')?.getAttribute("aria-label") || "";
    const avgMatch = avgLabel.match(/([0-9.]+)\\s+out of 5/);
    const extRating = avgMatch ? parseFloat(avgMatch[1]) : 0.0;

    const opts = Array.from(document.querySelectorAll('[aria-label="Review options"]'));
    const seenKeys = new Set();
    const reviews = [];

    for (const btn of opts) {{
      let card = btn.parentElement;
      for (let d = 0; d < 6 && card; d++) {{
        if (card.querySelector('[aria-label$="out of 5 stars"]') && card.querySelector('[aria-label="Helpful"]')) break;
        card = card.parentElement;
      }}
      if (!card) continue;
      const starLabel = card.querySelector('[aria-label$="out of 5 stars"]')?.getAttribute("aria-label") || "";
      const sm = starLabel.match(/^(\\d+)\\s+out of 5 stars/i);
      if (!sm) continue;
      const rating = parseInt(sm[1], 10);

      const lines = (card.innerText || "").split("\\n").map(s => s.trim()).filter(Boolean);
      if (lines.length < 3) continue;
      const author = lines[0];
      const reviewTime = lines[1];
      let helpfulCount = 0;
      let endIdx = lines.length;
      const last = lines[lines.length - 1];
      const hm = last.match(/^(\\d+)\\s+people?\\s+found this review/i);
      if (hm) {{
        helpfulCount = parseInt(hm[1], 10);
        endIdx -= 1;
      }} else if (/^1\\s+person\\s+found this review/i.test(last)) {{
        helpfulCount = 1;
        endIdx -= 1;
      }} else if (/was this helpful\\??/i.test(last)) {{
        endIdx -= 1;
      }}
      const content = lines.slice(2, endIdx).join("\\n").trim();
      if (!content) continue;

      const dedupKey = `${{author}}|${{reviewTime}}|${{content.slice(0, 60)}}`;
      if (seenKeys.has(dedupKey)) continue;
      seenKeys.add(dedupKey);

      reviews.push({{
        extension_id: id,
        extension_name: title,
        rating,
        author,
        review_time: reviewTime,
        content,
        helpful_count: helpfulCount,
        ext_rating: extRating,
        extension_url: pageUrl,
        source_key: sKey,
      }});
    }}
    return {{ extension_id: id, extension_name: title, reviews }};
  }}, extId, sourceKey, url);
}}

const output = [];
try {{
  if (cfg.mode === "search") {{
    for (const kw of cfg.keywords) {{
      const searchUrl = `https://chromewebstore.google.com/search/${{encodeURIComponent(kw)}}?hl=${{encodeURIComponent(cfg.lang || "en")}}`;
      await page.goto(searchUrl);
      await page.waitForTimeout(2800);
      const extIds = await page.evaluate((limit) => {{
        const links = Array.from(document.querySelectorAll('a[href*="/detail/"]'));
        const ids = [];
        const seen = new Set();
        for (const a of links) {{
          const m = (a.getAttribute("href") || "").match(/\\/detail\\/[^/]+\\/([a-p]{{32}})/);
          if (!m || seen.has(m[1])) continue;
          seen.add(m[1]);
          ids.push(m[1]);
          if (ids.length >= limit) break;
        }}
        return ids;
      }}, cfg.maxApps);

      for (const id of extIds) {{
        output.push(await extractExtReviews(id, kw));
      }}
    }}
  }} else {{
    for (const id of cfg.extIds) {{
      output.push(await extractExtReviews(id, `ext_${{id}}`));
    }}
  }}
  console.log("__MC_RESULT__:" + JSON.stringify({{ status: "ok", apps: output }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""


async def run_cws_ego_agent(cfg: CwsEgoAgentConfig) -> CwsEgoAgentReport:
    """Execute Chrome Web Store review collection via ego-lite browser."""
    mode = "detail" if cfg.mode == "detail" else "search"
    if mode == "search" and not cfg.keywords:
        return CwsEgoAgentReport(status="error", message="搜索模式至少需要提供一个关键词")

    ext_ids = [extract_extension_id(s) for s in cfg.specified_ids]
    ext_ids = [i for i in ext_ids if i]
    if mode == "detail" and not ext_ids:
        return CwsEgoAgentReport(status="error", message="详情模式至少需要提供一个有效的扩展 ID 或链接")

    config.SAVE_DATA_OPTION = cfg.save_option
    crawler_type_var.set(mode)

    writer = AsyncFileWriter(platform="cws", crawler_type=mode)
    known_ids = writer.get_all_existing_raw_ids("contents")
    if known_ids:
        utils.logger.info(f"[cws.ego_agent] 已加载历史去重 ID {len(known_ids)} 条")

    target_per_app = max(20, cfg.max_notes * 2)
    effective_max_apps = max(cfg.max_apps_per_keyword, min(15, (cfg.max_notes + 49) // 50))
    effective_load_more = max(cfg.max_load_more, min(50, (cfg.max_notes + 9) // 10))
    script = _build_collect_script(
        space_name=cfg.space_name,
        mode=mode,
        keywords=cfg.keywords,
        ext_ids=ext_ids,
        lang=cfg.lang or "en",
        sort_by=cfg.sort_by or "recent",
        max_apps=effective_max_apps,
        max_load_more=effective_load_more,
        target_reviews_per_app=target_per_app,
        min_delay_sec=cfg.min_delay_sec,
        max_delay_sec=cfg.max_delay_sec,
    )
    raw_res = await _run_ego_nodejs(script)
    apps = raw_res.get("apps") or []

    allowed_ratings = parse_rating_set(cfg.rating_filter)
    report = CwsEgoAgentReport(
        status="completed",
        keywords_processed=len(cfg.keywords) if mode == "search" else len(ext_ids),
    )

    for app in apps:
        if report.reviews_saved >= cfg.max_notes:
            break
        report.apps_processed += 1
        for item in app.get("reviews") or []:
            if report.reviews_saved >= cfg.max_notes:
                break
            rid = cws_store.make_cws_review_id(
                item["extension_id"],
                item.get("author", ""),
                item.get("review_time", ""),
                item.get("content", ""),
            )
            if rid in known_ids:
                report.skipped_existing += 1
                continue
            if int(item.get("rating") or 0) not in allowed_ratings:
                report.skipped_filtered += 1
                continue
            if cfg.min_content_len > 0 and len(item.get("content", "").strip()) < cfg.min_content_len:
                report.skipped_filtered += 1
                continue

            source_keyword_var.set(item.get("source_key") or "cws")
            item["review_id"] = rid
            saved = await cws_store.save_cws_review(item)
            if saved:
                known_ids.add(rid)
                report.reviews_saved += 1
                report.review_ids.append(rid)

    report.message = (
        f"采集完成：共检索 {report.apps_processed} 个扩展，"
        f"落盘 {report.reviews_saved} 条评论（去重跳过 {report.skipped_existing} 条，"
        f"星级/字数过滤 {report.skipped_filtered} 条）"
    )
    return report
