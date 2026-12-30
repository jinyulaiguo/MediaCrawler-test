import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, BarChart3, Filter } from 'lucide-react'
import { dataApi } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'

export function BossInsightsPanel() {
  const [excludeHeadhunter, setExcludeHeadhunter] = useState(true)
  const [activeOnly, setActiveOnly] = useState(true)
  const [minSamples, setMinSamples] = useState(1)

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
              onChange={(e) => setExcludeHeadhunter(e.target.checked)}
              className="accent-cyan-400"
            />
            剔除猎头代招
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer text-cyber-text-primary">
            <input
              type="checkbox"
              checked={activeOnly}
              onChange={(e) => setActiveOnly(e.target.checked)}
              className="accent-cyan-400"
            />
            仅看近期活跃
          </label>
          <label className="inline-flex items-center gap-1.5 text-cyber-text-secondary">
            <span>最小样本数:</span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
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
    </div>
  )
}
