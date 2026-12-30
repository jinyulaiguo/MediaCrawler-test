# -*- coding: utf-8 -*-
"""G2 混合采集器：基于 ego-lite 浏览器提取 SaaS 竞品优缺点与业务痛点并落盘。"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Dict, List, Set

import config
from store import g2 as g2_store
from tools import utils
from tools.async_file_writer import AsyncFileWriter
from var import crawler_type_var, source_keyword_var

_RESULT_PREFIX = "__MC_RESULT__:"
_SLUG_IN_URL_RE = re.compile(r"g2\.com/products/([^/?#]+)", re.IGNORECASE)

_RATING_FILTER_MAP: Dict[str, List[int]] = {
    "1_3": [1, 2, 3],
    "1_2": [1, 2],
    "1": [1],
    "all": [1, 2, 3, 4, 5],
}


@dataclass
class G2EgoAgentConfig:
    mode: str = "search"  # "search" | "detail"
    keywords: List[str] = field(default_factory=list)
    specified_ids: List[str] = field(default_factory=list)
    rating_filter: str = "1_3"
    sort_by: str = "most_recent"  # "most_recent" | "most_helpful" | "g2_default"
    min_content_len: int = 10
    max_notes: int = 20
    min_delay_sec: float = 2.0
    max_delay_sec: float = 5.0
    space_name: str = "g2-ego-agent"
    save_option: str = "jsonl"


@dataclass
class G2EgoAgentReport:
    status: str
    keywords_processed: int = 0
    products_processed: int = 0
    reviews_saved: int = 0
    skipped_existing: int = 0
    skipped_filtered: int = 0
    review_ids: List[str] = field(default_factory=list)
    risk_detected: bool = False
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def extract_product_slug(raw: str) -> str:
    """Extract G2 product slug from URL or normalize product name to slug."""
    text = (raw or "").strip()
    if not text:
        return ""
    m = _SLUG_IN_URL_RE.search(text)
    if m:
        return m.group(1).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug


def parse_rating_list(rating_filter: str) -> List[int]:
    return _RATING_FILTER_MAP.get((rating_filter or "1_3").strip().lower(), [1, 2, 3])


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
    targets: List[Dict[str, str]],
    ratings: List[int],
    sort_by: str,
    min_delay_sec: float = 2.0,
    max_delay_sec: float = 5.0,
    max_notes: int = 20,
) -> str:
    max_pages = min(40, max(1, (max_notes + 7) // 8))
    payload = json.dumps(
        {
            "spaceName": space_name,
            "targets": targets,
            "ratings": ratings,
            "sortBy": sort_by,
            "maxPages": max_pages,
            "targetReviews": max(20, max_notes * 2),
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

function buildReviewUrl(slug) {{
  const params = new URLSearchParams();
  if (cfg.sortBy && cfg.sortBy !== "g2_default") {{
    params.set("order", cfg.sortBy);
  }}
  if (cfg.ratings && cfg.ratings.length > 0 && cfg.ratings.length < 5) {{
    for (const r of cfg.ratings) {{
      params.append("filters[nps_score][]", String(r));
    }}
  }}
  const qs = params.toString();
  return `https://www.g2.com/products/${{encodeURIComponent(slug)}}/reviews${{qs ? "?" + qs : ""}}`;
}}

const output = [];
let riskDetected = false;

try {{
  for (const t of cfg.targets) {{
    const url = buildReviewUrl(t.slug);
    try {{
      await page.goto(url, {{ waitUntil: "domcontentloaded" }});
    }} catch (e) {{
      // Continue when navigation commits in interactive state
    }}
    await randWait();

    const seenReviews = new Set();
    const allReviews = [];
    let prodName = t.slug;

    for (let pageNo = 1; pageNo <= cfg.maxPages; pageNo++) {{
      const res = await page.evaluate((ctx) => {{
        const {{ slug, sourceKey, pageUrl }} = ctx;
        const hasCaptcha = Boolean(
          document.querySelector('iframe[src*="captcha-delivery"], script[src*="captcha-delivery"]')
        );
        if (hasCaptcha) {{
          return {{ risk: true, slug, reviews: [] }};
        }}

        const productName = (
          document.querySelector("h1")?.innerText ||
          document.title.split("Reviews")[0] ||
          slug
        ).trim();

        const articles = Array.from(document.querySelectorAll("article[id*='review']"));
        const reviews = [];

        for (const art of articles) {{
          const rawId = art.id || "";
          const idMatch = rawId.match(/(\\d+)$/);
          const reviewId = idMatch ? `g2_${{idMatch[1]}}` : rawId;
          if (!reviewId) continue;

          const lines = (art.innerText || "").split("\\n").map(s => s.trim()).filter(Boolean);
          let rating = 0;
          let ratingIdx = -1;
          for (let i = 0; i < lines.length; i++) {{
            const rm = lines[i].match(/^([1-5])(?:\\.\\d)?\\/5$/);
            if (rm) {{
              rating = parseInt(rm[1], 10);
              ratingIdx = i;
              break;
            }}
          }}

          let author = lines[0] || "";
          let authorRole = "";
          let companySize = "";
          let reviewTime = "";
          let title = "";

          for (let i = 0; i < (ratingIdx > 0 ? ratingIdx : Math.min(8, lines.length)); i++) {{
            const line = lines[i];
            if (/^\\d{{1,2}}\\/\\d{{1,2}}\\/\\d{{4}}$/.test(line)) {{
              reviewTime = line;
            }} else if (/^(Small-Business|Mid-Market|Enterprise)/i.test(line)) {{
              companySize = line;
            }} else if (line.startsWith('"') && line.endsWith('"')) {{
              title = line.slice(1, -1);
            }} else if (i === 1 && !/^(Guest users|Current User|Validated)/i.test(line)) {{
              authorRole = line;
            }}
          }}

          function extractSection(prefix) {{
            const start = lines.findIndex(l => l.toLowerCase().startsWith(prefix.toLowerCase()));
            if (start === -1) return "";
            const buf = [];
            for (let j = start + 1; j < lines.length; j++) {{
              const l = lines[j];
              if (
                l.startsWith("Review collected by and hosted on G2") ||
                l.startsWith("What do you like best") ||
                l.startsWith("What do you dislike") ||
                l.startsWith("What problems is") ||
                l === "Show More"
              ) {{
                if (buf.length > 0 || l.startsWith("What ")) break;
                continue;
              }}
              buf.push(l);
            }}
            return buf.join(" ").trim();
          }}

          const pros = extractSection("What do you like best");
          const cons = extractSection("What do you dislike");
          const problemsSolved = extractSection("What problems is");

          reviews.push({{
            review_id: reviewId,
            product_slug: slug,
            product_name: productName,
            rating,
            title,
            pros,
            cons,
            problems_solved: problemsSolved,
            author,
            author_role: authorRole,
            company_size: companySize,
            review_time: reviewTime,
            review_url: `${{pageUrl.split("?")[0]}}#${{rawId}}`,
            source_key: sourceKey,
          }});
        }}
        return {{ risk: false, slug, product_name: productName, reviews }};
      }}, {{ slug: t.slug, sourceKey: t.sourceKey, pageUrl: url }});

      if (res.risk) {{
        riskDetected = true;
        break;
      }}
      prodName = res.product_name || prodName;
      let added = 0;
      for (const r of res.reviews || []) {{
        if (!seenReviews.has(r.review_id)) {{
          seenReviews.add(r.review_id);
          allReviews.push(r);
          added += 1;
        }}
      }}
      if (added === 0 || allReviews.length >= cfg.targetReviews || pageNo >= cfg.maxPages) break;

      const clickedNext = await page.evaluate(() => {{
        const nextBtn =
          document.querySelector('a[rel="next"], a[aria-label*="Next"], button[aria-label*="Next"]') ||
          Array.from(document.querySelectorAll('a, button')).find(
            (el) => /^next$/i.test((el.innerText || '').trim()) && !el.disabled
          );
        if (!nextBtn) return false;
        nextBtn.scrollIntoView({{ block: "center" }});
        nextBtn.click();
        return true;
      }});
      if (!clickedNext) break;
      await randWait();
    }}

    if (riskDetected) break;
    output.push({{ risk: false, slug: t.slug, product_name: prodName, reviews: allReviews }});
  }}
  console.log("__MC_RESULT__:" + JSON.stringify({{ status: riskDetected ? "risk_blocked" : "ok", products: output }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""


async def run_g2_ego_agent(cfg: G2EgoAgentConfig) -> G2EgoAgentReport:
    """Execute G2 review collection via ego-lite browser."""
    mode = "detail" if cfg.mode == "detail" else "search"
    raw_inputs = cfg.specified_ids if mode == "detail" else cfg.keywords
    if not raw_inputs:
        msg = "详情模式至少需要提供一个 G2 产品链接或名称" if mode == "detail" else "搜索模式至少需要提供一个产品关键词"
        return G2EgoAgentReport(status="error", message=msg)

    targets: List[Dict[str, str]] = []
    for raw in raw_inputs:
        slug = extract_product_slug(raw)
        if slug:
            targets.append({"slug": slug, "sourceKey": raw.strip() if mode == "search" else f"g2_{slug}"})
    if not targets:
        return G2EgoAgentReport(status="error", message="未能解析出有效的 G2 产品标识")

    config.SAVE_DATA_OPTION = cfg.save_option
    crawler_type_var.set(mode)

    writer = AsyncFileWriter(platform="g2", crawler_type=mode)
    known_ids = writer.get_all_existing_raw_ids("contents")
    if known_ids:
        utils.logger.info(f"[g2.ego_agent] 已加载历史去重 ID {len(known_ids)} 条")

    ratings = parse_rating_list(cfg.rating_filter)
    allowed_set: Set[int] = set(ratings)
    script = _build_collect_script(
        space_name=cfg.space_name,
        targets=targets,
        ratings=ratings,
        sort_by=cfg.sort_by or "most_recent",
        min_delay_sec=cfg.min_delay_sec,
        max_delay_sec=cfg.max_delay_sec,
        max_notes=cfg.max_notes,
    )
    raw_res = await _run_ego_nodejs(script)
    if raw_res.get("status") == "risk_blocked":
        return G2EgoAgentReport(
            status="risk_blocked",
            risk_detected=True,
            message="G2 触发了 DataDome 人机验证，请先在 ego-browser 窗口手动完成验证并登录后重试",
        )

    products = raw_res.get("products") or []
    report = G2EgoAgentReport(status="completed", keywords_processed=len(targets))

    for prod in products:
        if report.reviews_saved >= cfg.max_notes:
            break
        report.products_processed += 1
        for item in prod.get("reviews") or []:
            if report.reviews_saved >= cfg.max_notes:
                break
            rid = str(item.get("review_id") or "").strip()
            if not rid:
                continue
            if rid in known_ids:
                report.skipped_existing += 1
                continue
            if int(item.get("rating") or 0) not in allowed_set:
                report.skipped_filtered += 1
                continue
            pain_text = f"{item.get('cons', '')} {item.get('pros', '')}".strip()
            if cfg.min_content_len > 0 and len(pain_text) < cfg.min_content_len:
                report.skipped_filtered += 1
                continue

            source_keyword_var.set(item.get("source_key") or prod.get("slug") or "g2")
            saved = await g2_store.save_g2_review(item)
            if saved:
                known_ids.add(rid)
                report.reviews_saved += 1
                report.review_ids.append(rid)

    report.message = (
        f"采集完成：共检索 {report.products_processed} 个产品，"
        f"落盘 {report.reviews_saved} 条评测（去重跳过 {report.skipped_existing} 条，"
        f"星级/字数过滤 {report.skipped_filtered} 条）"
    )
    return report
