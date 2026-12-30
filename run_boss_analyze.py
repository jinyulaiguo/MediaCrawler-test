# -*- coding: utf-8 -*-
"""BOSS 直聘一期 MVP 清洗与洞察分析 CLI 脚本。"""

import argparse
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from analytics.boss_analyzer import compute_boss_insights, load_boss_records


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="清洗并统计 BOSS 直聘采集数据")
    parser.add_argument("--data-dir", default="data", help="数据根目录（默认 data）")
    parser.add_argument("--min-samples", type=int, default=3, help="城市×经验分组最小样本数（默认 3）")
    parser.add_argument("--include-headhunter", action="store_true", help="不剔除猎头代招岗位")
    parser.add_argument("--include-inactive", action="store_true", help="不剔除长期不活跃僵尸岗")
    parser.add_argument("--export-clean", default="", help="导出清洗后干净 JSONL 路径（可选）")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    data_dir = Path(args.data_dir)
    records = load_boss_records(data_dir)
    insights = compute_boss_insights(
        records,
        exclude_headhunter=not args.include_headhunter,
        active_only=not args.include_inactive,
        min_samples=max(1, args.min_samples),
        include_clean_records=bool(args.export_clean),
    )

    s = insights["summary"]
    print("=== BOSS 直聘清洗与大盘概览 ===")
    print(
        f"原始去重样本: {s['raw_total']} 条 | 业务去重剔除: {s['duplicate_removed']} 条 | "
        f"猎头代招: {s['headhunter_count']} 条 | 不活跃/僵尸岗: {s['inactive_count']} 条"
    )
    print(
        f"实习/兼职日薪: {s['daily_or_hourly_count']} 条 | 无效/虚标薪资: {s['invalid_salary_count']} 条 | "
        f"纳入分析有效样本: {s['analyzed_count']} 条（有效月薪 {s['valid_salary_count']} 条）"
    )
    if s["median_monthly_k"] is not None:
        print(
            f"折合12薪月薪中位数: {s['median_monthly_k']}K "
            f"(P25={s['p25_monthly_k']}K ~ P75={s['p75_monthly_k']}K) | "
            f"预估年包中位数: {s['median_annual_w']}万"
        )

    if insights["city_exp_matrix"]:
        print("\n=== 城市 × 工作年限 薪资矩阵 ===")
        for row in insights["city_exp_matrix"]:
            print(
                f"{row['city']} | {row['experience']} | 样本 {row['job_count']} | "
                f"中位数 {row['median_monthly_k']}K (P25={row['p25_monthly_k']}K, P75={row['p75_monthly_k']}K) | "
                f"年包 {row['median_annual_w']}万"
            )

    if insights["skill_quadrant"]:
        print("\n=== 技能频次与薪资溢价 ===")
        for sk in insights["skill_quadrant"][:12]:
            prem = f"{sk['premium_pct']:+.1f}%" if sk["premium_pct"] is not None else "-"
            med = f"{sk['median_monthly_k']}K" if sk["median_monthly_k"] is not None else "-"
            print(
                f"{sk['skill']:<20} | 岗位 {sk['job_count']} ({sk['rate_pct']}%) | "
                f"中位数 {med} | 溢价 {prem} | {sk['quadrant']}"
            )

    if args.export_clean and insights.get("clean_records") is not None:
        out_path = Path(args.export_clean)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            for item in insights["clean_records"]:
                f.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
        print(f"\n已导出清洗后语料 {len(insights['clean_records'])} 条 -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
