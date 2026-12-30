import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { RefreshCw, BarChart3, Filter, Sparkles, X, ExternalLink, Maximize2, FileDown } from 'lucide-react'
import { toast } from 'sonner'
import { dataApi } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { MarkdownReport } from './MarkdownReport'

export function BossInsightsPanel() {
  const [excludeHeadhunter, setExcludeHeadhunter] = useState(true)
  const [activeOnly, setActiveOnly] = useState(true)
  const [minSamples, setMinSamples] = useState(1)
  const [drilldown, setDrilldown] = useState<{ title: string; jobIds: string[] } | null>(null)
  const [isReportFullscreen, setIsReportFullscreen] = useState(false)

  useEffect(() => {
    if (!isReportFullscreen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsReportFullscreen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isReportFullscreen])

  const handleExportPdf = () => {
    window.print()
  }

  const { data, isLoading, isError, refetch, isRefetching } = useQuery({
    queryKey: ['bossInsights', excludeHeadhunter, activeOnly, minSamples],
    queryFn: async () => {
      const res = await dataApi.getBossInsights({
        exclude_headhunter: excludeHeadhunter,
        active_only: activeOnly,
        min_samples: minSamples,
      })
      return res.data
    },
  })

  const reduceMutation = useMutation({
    mutationFn: (force: boolean) =>
      dataApi.generateBossReduceReport({
        exclude_headhunter: excludeHeadhunter,
        active_only: activeOnly,
        min_samples: minSamples,
        force,
      }),
    onSuccess: (res) => {
      const status = (res.data as { status?: string })?.status
      toast.success(status === 'cached' ? '已命中最新缓存研报' : '已生成最新 AI 深度研报并写入缓存')
      refetch()
    },
    onError: (err: unknown) => {
      const e = err as { code?: string; message?: string; response?: { data?: { detail?: string } } }
      const msg =
        e?.response?.data?.detail ||
        (e?.code === 'ECONNABORTED' || (e?.message || '').includes('timeout')
          ? '生成研报超时，请稍后点击「重新计算」查看结果'
          : e?.message || '生成研报失败，请检查后端日志或 .env 配置')
      toast.error(msg)
    },
  })

  if (isLoading) {
    return (
      <div className="p-8 text-center text-sm font-mono text-cyber-text-muted">
        正在清洗并计算 BOSS 直聘岗位数据...
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div className="p-8 text-center text-sm font-mono text-rose-400">
        加载分析结果失败，请确认后端服务已启动。
      </div>
    )
  }

  const s = data.summary
  const jobMap = data.job_details_map || {}

  return (
    <div className="space-y-4 overflow-y-auto pr-1 pb-4">
      {/* Filter Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-lg bg-cyber-bg-secondary/60 border border-cyber-border-subtle">
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <span className="inline-flex items-center gap-1 text-cyber-text-muted font-mono">
            <Filter className="w-3.5 h-3.5" />
            分析清洗口径:
          </span>
          <label className="inline-flex items-center gap-1.5 cursor-pointer text-cyber-text-primary">
            <input
              type="checkbox"
              checked={excludeHeadhunter}
              onChange={(e) => {
                setExcludeHeadhunter(e.target.checked)
                setDrilldown(null)
              }}
              className="accent-cyan-400"
            />
            剔除猎头代招
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer text-cyber-text-primary">
            <input
              type="checkbox"
              checked={activeOnly}
              onChange={(e) => {
                setActiveOnly(e.target.checked)
                setDrilldown(null)
              }}
              className="accent-cyan-400"
            />
            仅看近期活跃
          </label>
          <label className="inline-flex items-center gap-1.5 text-cyber-text-secondary">
            <span>最小样本数:</span>
            <select
              value={minSamples}
              onChange={(e) => {
                setMinSamples(Number(e.target.value))
                setDrilldown(null)
              }}
              className="px-2 py-0.5 rounded bg-cyber-bg-panel border border-cyber-border-subtle text-cyber-text-primary"
            >
              <option value={1}>1 条 (测试/小样本)</option>
              <option value={3}>3 条</option>
              <option value={5}>5 条</option>
              <option value={10}>10 条</option>
            </select>
          </label>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={() => refetch()}
          disabled={isRefetching}
          className="h-7 text-xs font-mono"
        >
          <RefreshCw className={`w-3.5 h-3.5 mr-1 ${isRefetching ? 'animate-spin' : ''}`} />
          重新计算
        </Button>
      </div>

      {/* Noise & Funnel Report */}
      <div className="p-3 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle">
        <div className="text-xs font-mono text-cyber-text-muted mb-2">
          数据清洗漏斗（采集保留全量，分析侧自动识别并展示各类别数量）
        </div>
        <div className="flex flex-wrap gap-2 text-xs font-mono">
          <Badge variant="default">原始去重: {s.raw_total}</Badge>
          <Badge variant="default">同企同岗去重剔除: {s.duplicate_removed}</Badge>
          <Badge className="bg-amber-500/15 text-amber-300 border-amber-500/30">
            猎头代招: {s.headhunter_count}
          </Badge>
          <Badge className="bg-slate-500/20 text-slate-300 border-slate-500/30">
            不活跃/僵尸岗: {s.inactive_count}
          </Badge>
          <Badge className="bg-purple-500/15 text-purple-300 border-purple-500/30">
            实习日薪/时薪: {s.daily_or_hourly_count}
          </Badge>
          <Badge className="bg-rose-500/15 text-rose-300 border-rose-500/30">
            面议/虚标无效薪资: {s.invalid_salary_count}
          </Badge>
          <Badge className="bg-emerald-500/15 text-emerald-300 border-emerald-500/30">
            纳入分析有效岗位: {s.analyzed_count}
          </Badge>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-3 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle">
          <div className="text-[11px] text-cyber-text-muted">有效月薪样本</div>
          <div className="text-xl font-mono font-bold text-cyber-neon-cyan mt-1">
            {s.valid_salary_count} <span className="text-xs font-normal text-cyber-text-muted">条</span>
          </div>
        </div>
        <div className="p-3 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle">
          <div className="text-[11px] text-cyber-text-muted">折合 12 薪月薪中位数</div>
          <div className="text-xl font-mono font-bold text-emerald-400 mt-1">
            {s.median_monthly_k !== null ? `${s.median_monthly_k}K` : '-'}
          </div>
        </div>
        <div className="p-3 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle">
          <div className="text-[11px] text-cyber-text-muted">主流区间 (P25 – P75)</div>
          <div className="text-lg font-mono font-semibold text-cyber-text-primary mt-1">
            {s.p25_monthly_k !== null && s.p75_monthly_k !== null
              ? `${s.p25_monthly_k}K - ${s.p75_monthly_k}K`
              : '-'}
          </div>
        </div>
        <div className="p-3 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle">
          <div className="text-[11px] text-cyber-text-muted">预估年包中位数</div>
          <div className="text-xl font-mono font-bold text-amber-300 mt-1">
            {s.median_annual_w !== null ? `${s.median_annual_w} 万` : '-'}
          </div>
        </div>
      </div>

      {/* City x Experience Salary Matrix */}
      <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle overflow-hidden">
        <div className="px-3 py-2 border-b border-cyber-border-subtle flex items-center gap-2 text-xs font-mono font-semibold text-cyber-text-primary">
          <BarChart3 className="w-3.5 h-3.5 text-cyber-neon-cyan" />
          城市 × 工作年限 薪资定价矩阵
        </div>
        {data.city_exp_matrix.length === 0 ? (
          <div className="p-4 text-xs text-cyber-text-muted font-mono">
            暂无满足最小样本数 ({minSamples}) 的城市×年限分组，可先调低“最小样本数”或采集更多 BOSS 岗位。
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-cyber-bg-secondary/70 text-cyber-text-muted font-mono">
                <tr>
                  <th className="px-3 py-2">城市</th>
                  <th className="px-3 py-2">经验要求</th>
                  <th className="px-3 py-2">样本数</th>
                  <th className="px-3 py-2">P25</th>
                  <th className="px-3 py-2">中位数 (12薪)</th>
                  <th className="px-3 py-2">P75</th>
                  <th className="px-3 py-2">预估年包</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cyber-border-subtle/50 font-mono">
                {data.city_exp_matrix.map((row, idx) => (
                  <tr key={`${row.city}-${row.experience}-${idx}`} className="hover:bg-cyber-bg-secondary/40">
                    <td className="px-3 py-1.5 text-cyber-text-primary">{row.city}</td>
                    <td className="px-3 py-1.5 text-cyber-text-secondary">{row.experience}</td>
                    <td className="px-3 py-1.5">{row.job_count}</td>
                    <td className="px-3 py-1.5 text-cyber-text-muted">{row.p25_monthly_k}K</td>
                    <td className="px-3 py-1.5 text-emerald-400 font-semibold">{row.median_monthly_k}K</td>
                    <td className="px-3 py-1.5 text-cyber-text-muted">{row.p75_monthly_k}K</td>
                    <td className="px-3 py-1.5 text-amber-300">{row.median_annual_w}万</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Role Salary & Skill Co-occurrence */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle p-3">
          <div className="text-xs font-mono font-semibold text-cyber-text-primary mb-2">
            标准岗位类别薪资对比（已归一化）
          </div>
          {!data.role_salary_stats || data.role_salary_stats.length === 0 ? (
            <div className="text-xs font-mono text-cyber-text-muted">暂无岗位分类统计。</div>
          ) : (
            <div className="space-y-1.5 text-xs font-mono">
              {data.role_salary_stats.map((r) => (
                <div key={r.role} className="flex items-center justify-between">
                  <span className="text-cyber-text-primary truncate">{r.role}</span>
                  <span className="text-cyber-text-muted">
                    {r.job_count} 岗 ·{' '}
                    <span className="text-emerald-400">
                      {r.median_monthly_k !== null ? `${r.median_monthly_k}K` : '-'}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle p-3">
          <div className="text-xs font-mono font-semibold text-cyber-text-primary mb-2">
            高频技能共现组合 (Pairs)
          </div>
          {!data.skill_cooccurrence || data.skill_cooccurrence.length === 0 ? (
            <div className="text-xs font-mono text-cyber-text-muted">暂无技能共现组合。</div>
          ) : (
            <div className="space-y-1.5 text-xs font-mono">
              {data.skill_cooccurrence.map((c) => (
                <div key={c.pair} className="flex items-center justify-between">
                  <span className="text-cyber-neon-cyan truncate">{c.pair}</span>
                  <span className="text-cyber-text-muted">{c.count} 次</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Skill Quadrant */}
      <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle overflow-hidden">
        <div className="px-3 py-2 border-b border-cyber-border-subtle text-xs font-mono font-semibold text-cyber-text-primary">
          技能频次与高薪溢价四象限（对比大盘中位数）
        </div>
        {data.skill_quadrant.length === 0 ? (
          <div className="p-4 text-xs text-cyber-text-muted font-mono">暂无匹配技能数据。</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-cyber-bg-secondary/70 text-cyber-text-muted font-mono">
                <tr>
                  <th className="px-3 py-2">技能 / 技术栈</th>
                  <th className="px-3 py-2">出现岗数</th>
                  <th className="px-3 py-2">出现率</th>
                  <th className="px-3 py-2">对应月薪中位数</th>
                  <th className="px-3 py-2">相对大盘溢价</th>
                  <th className="px-3 py-2">象限归类</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cyber-border-subtle/50 font-mono">
                {data.skill_quadrant.map((sk) => (
                  <tr key={sk.skill} className="hover:bg-cyber-bg-secondary/40">
                    <td className="px-3 py-1.5 text-cyber-text-primary font-medium">{sk.skill}</td>
                    <td className="px-3 py-1.5">{sk.job_count}</td>
                    <td className="px-3 py-1.5">{sk.rate_pct}%</td>
                    <td className="px-3 py-1.5 text-cyber-neon-cyan">
                      {sk.median_monthly_k !== null ? `${sk.median_monthly_k}K` : '-'}
                    </td>
                    <td
                      className={`px-3 py-1.5 font-semibold ${
                        (sk.premium_pct ?? 0) >= 5
                          ? 'text-emerald-400'
                          : (sk.premium_pct ?? 0) <= -5
                            ? 'text-rose-400'
                            : 'text-cyber-text-secondary'
                      }`}
                    >
                      {sk.premium_pct !== null
                        ? `${sk.premium_pct > 0 ? '+' : ''}${sk.premium_pct}%`
                        : '-'}
                    </td>
                    <td className="px-3 py-1.5 text-cyber-text-secondary">{sk.quadrant}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* LLM Business & Pain Point Insights (Clickable Drill-down) */}
      {data.llm_insights && (
        <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle p-3 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cyber-border-subtle pb-2">
            <span className="text-xs font-mono font-semibold text-cyber-text-primary">
              LLM 业务场景与企业痛点洞察（点击条目可溯源原始 JD）
            </span>
            <span className="text-[11px] font-mono text-cyber-text-muted">
              已抽取 {data.llm_insights.extracted_count} 条 · 待抽取 {data.llm_insights.pending_count} 条
            </span>
          </div>

          {data.llm_insights.extracted_count === 0 ? (
            <div className="text-xs font-mono text-cyber-text-muted py-2">
              暂无大模型抽取缓存。配置本地 .env 后，可通过 CLI 脚本执行增量抽取与归一化。
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="p-2.5 rounded bg-cyber-bg-secondary/50 border border-cyber-border-subtle/60">
                <div className="font-mono text-[11px] text-cyber-neon-cyan mb-2">Top 业务落地场景</div>
                <div className="space-y-1">
                  {data.llm_insights.top_scenarios.map((item) => (
                    <button
                      key={item.name}
                      type="button"
                      onClick={() =>
                        setDrilldown({ title: `业务场景：${item.name}`, jobIds: item.job_ids || [] })
                      }
                      className="w-full flex items-center justify-between text-left hover:bg-cyber-bg-panel px-1.5 py-0.5 rounded transition-colors"
                    >
                      <span className="text-cyber-text-primary hover:text-cyber-neon-cyan truncate">
                        {item.name}
                      </span>
                      <span className="font-mono text-cyber-text-muted">{item.count}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-2.5 rounded bg-cyber-bg-secondary/50 border border-cyber-border-subtle/60">
                <div className="font-mono text-[11px] text-amber-300 mb-2">高频技术 / 业务痛点</div>
                <div className="space-y-1">
                  {data.llm_insights.top_pain_points.map((item) => (
                    <button
                      key={item.name}
                      type="button"
                      onClick={() =>
                        setDrilldown({ title: `共性痛点：${item.name}`, jobIds: item.job_ids || [] })
                      }
                      className="w-full flex items-center justify-between gap-2 text-left hover:bg-cyber-bg-panel px-1.5 py-0.5 rounded transition-colors"
                    >
                      <span className="text-cyber-text-primary hover:text-amber-300 truncate">
                        {item.name}
                      </span>
                      <span className="font-mono text-cyber-text-muted">{item.count}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-2.5 rounded bg-cyber-bg-secondary/50 border border-cyber-border-subtle/60">
                <div className="font-mono text-[11px] text-emerald-400 mb-2">岗位真实性质分布</div>
                <div className="space-y-1">
                  {data.llm_insights.role_nature_dist.map((item) => (
                    <div key={item.name} className="flex items-center justify-between px-1.5 py-0.5">
                      <span className="text-cyber-text-primary">{item.name}</span>
                      <span className="font-mono text-cyber-text-muted">{item.count}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {drilldown && (
            <div className="mt-2 p-3 rounded-lg bg-cyber-bg-primary border border-cyber-neon-cyan/40 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-mono font-semibold text-cyber-neon-cyan">
                  {drilldown.title}（关联 {drilldown.jobIds.length} 条岗位）
                </span>
                <button
                  type="button"
                  onClick={() => setDrilldown(null)}
                  className="text-cyber-text-muted hover:text-cyber-text-primary"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="max-h-64 overflow-y-auto space-y-2 pr-1">
                {drilldown.jobIds.map((jid) => {
                  const job = jobMap[jid]
                  if (!job) return null
                  return (
                    <div
                      key={jid}
                      className="p-2 rounded bg-cyber-bg-secondary/60 border border-cyber-border-subtle text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-cyber-text-primary">
                          {job.job_name} · {job.brand_name}
                        </span>
                        <span className="font-mono text-emerald-400">
                          {job.salary_desc} {job.equiv_monthly_k ? `(${job.equiv_monthly_k}K)` : ''}
                        </span>
                      </div>
                      <div className="text-[11px] font-mono text-cyber-text-muted flex items-center justify-between">
                        <span>
                          {job.city_name} · {job.experience} · {job.boss_active}
                        </span>
                        {job.job_url && (
                          <a
                            href={job.job_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-0.5 text-cyber-neon-cyan hover:underline"
                          >
                            原帖 <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </div>
                      {job.post_description && (
                        <p className="text-[11px] text-cyber-text-secondary whitespace-pre-wrap line-clamp-4">
                          {job.post_description}
                        </p>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Stage 3: Reduce Global Report & Top Skill Tier Breakdown */}
      <div className="rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle p-3 space-y-3 report-print-root">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cyber-border-subtle print:border-slate-300 pb-2">
          <div>
            <span className="text-xs font-mono font-semibold text-cyber-text-primary print:text-slate-900">
              AI 全局深度研报（Reduce）
            </span>
            {data.cached_report && (
              <span className="ml-2 text-[11px] font-mono text-cyber-text-muted print:text-slate-600">
                缓存于 {data.cached_report.updated_at} ({data.cached_report.model})
                {data.cached_report.is_stale && (
                  <span className="ml-2 text-amber-400 no-print">· 数据已更新，建议重新生成</span>
                )}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 no-print">
            {data.cached_report && (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setIsReportFullscreen(true)}
                  className="h-7 text-xs font-mono text-cyber-text-secondary"
                >
                  <Maximize2 className="w-3.5 h-3.5 mr-1" />
                  全屏查看
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleExportPdf}
                  className="h-7 text-xs font-mono text-emerald-400 border-emerald-500/40"
                >
                  <FileDown className="w-3.5 h-3.5 mr-1" />
                  导出 PDF
                </Button>
              </>
            )}
            <Button
              variant="outline"
              size="sm"
              onClick={() => reduceMutation.mutate(false)}
              disabled={reduceMutation.isPending}
              className="h-7 text-xs font-mono text-cyber-neon-cyan border-cyber-neon-cyan/40"
            >
              <Sparkles className="w-3.5 h-3.5 mr-1" />
              {reduceMutation.isPending ? '正在生成研报...' : '生成 / 刷新洞察'}
            </Button>
            {data.cached_report && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => reduceMutation.mutate(true)}
                disabled={reduceMutation.isPending}
                className="h-7 text-xs font-mono text-cyber-text-secondary"
              >
                强制重算
              </Button>
            )}
          </div>
        </div>

        {!data.cached_report ? (
          <div className="text-xs font-mono text-cyber-text-muted py-2">
            当前筛选条件下暂无缓存研报。点击右上角「生成 / 刷新洞察」或通过 CLI 脚本生成。
          </div>
        ) : (
          <div className="space-y-3">
            <div className="p-3 rounded bg-cyber-bg-secondary/40 print:bg-white border border-cyber-border-subtle/60 print:border-none">
              <MarkdownReport content={data.cached_report.report_md} />
            </div>
            {data.cached_report.skill_tiers?.breakdown_md && (
              <div className="p-3 rounded bg-cyber-bg-secondary/40 print:bg-white border border-cyber-border-subtle/60 print:border-slate-300 space-y-1.5">
                <div className="text-xs font-mono font-semibold text-amber-300 print:text-slate-900">
                  Top 1 技能「{data.cached_report.skill_tiers.skill}」薪资能力梯度拆解（样本{' '}
                  {data.cached_report.skill_tiers.sample_count} 岗）
                </div>
                <MarkdownReport content={data.cached_report.skill_tiers.breakdown_md} />
              </div>
            )}
          </div>
        )}
      </div>

      {/* Fullscreen Report Modal (Portal to document.body to escape parent transform/backdrop-filter) */}
      {isReportFullscreen &&
        data.cached_report &&
        createPortal(
          <div className="fixed inset-0 z-[9999] bg-black/90 backdrop-blur-sm flex flex-col no-print">
            <div className="h-12 px-5 border-b border-cyber-border-subtle bg-cyber-bg-panel flex items-center justify-between flex-shrink-0">
              <div className="flex items-center gap-3">
                <span className="text-sm font-mono font-semibold text-cyber-neon-cyan">
                  AI 全局深度研报（全屏阅读）
                </span>
                <span className="text-xs font-mono text-cyber-text-muted">
                  {data.cached_report.updated_at} · {data.cached_report.model}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleExportPdf}
                  className="h-7 text-xs font-mono text-emerald-400 border-emerald-500/40"
                >
                  <FileDown className="w-3.5 h-3.5 mr-1" />
                  导出 PDF
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setIsReportFullscreen(false)}
                  className="h-7 text-xs font-mono"
                >
                  <X className="w-3.5 h-3.5 mr-1" />
                  退出全屏 (Esc)
                </Button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto px-6 py-6">
              <div className="max-w-6xl mx-auto space-y-5 bg-cyber-bg-panel border border-cyber-border-subtle rounded-xl p-6">
                <MarkdownReport content={data.cached_report.report_md} />
                {data.cached_report.skill_tiers?.breakdown_md && (
                  <div className="pt-4 border-t border-cyber-border-subtle space-y-2">
                    <div className="text-sm font-mono font-semibold text-amber-300">
                      Top 1 技能「{data.cached_report.skill_tiers.skill}」薪资能力梯度拆解（样本{' '}
                      {data.cached_report.skill_tiers.sample_count} 岗）
                    </div>
                    <MarkdownReport content={data.cached_report.skill_tiers.breakdown_md} />
                  </div>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  )
}
