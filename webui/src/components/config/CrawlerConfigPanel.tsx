import type { KeyboardEvent } from 'react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronUp, Play, SlidersHorizontal, Square, X } from 'lucide-react'
import { toast } from 'sonner'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Input } from '@/components/ui/input'
import { Checkbox } from '@/components/ui/checkbox'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { useCrawlerStore } from '@/store/crawlerStore'
import { useConfigOptions, useStartCrawler, useStopCrawler } from '@/hooks/useCrawler'
import { ParsedIdList } from './ParsedIdList'

const CRAWLER_MODE_LABELS: Record<string, string> = {
  search: '搜索关键词',
  detail: '指定笔记/视频',
  creator: '创作者主页',
}

const SAVE_LABELS: Record<string, string> = {
  jsonl: 'JSONL',
  json: 'JSON',
  csv: 'CSV',
  excel: 'Excel',
  sqlite: 'SQLite',
  db: 'MySQL/DB',
  mongodb: 'MongoDB',
}

const LOGIN_LABELS: Record<string, string> = {
  qrcode: '扫码登录',
  phone: '手机登录',
  cookie: 'Cookie 登录',
}

const XHS_FILTER_DEFS: {
  key: 'xhs_sort_type' | 'xhs_note_type' | 'xhs_publish_time' | 'xhs_search_scope' | 'xhs_location'
  label: string
  defaultValue: string
  options: { value: string; label: string }[]
}[] = [
  {
    key: 'xhs_sort_type',
    label: '排序依据',
    defaultValue: 'general',
    options: [
      { value: 'general', label: '综合' },
      { value: 'time_descending', label: '最新' },
      { value: 'popularity_descending', label: '最多点赞' },
      { value: 'comment_descending', label: '最多评论' },
      { value: 'collect_descending', label: '最多收藏' },
    ],
  },
  {
    key: 'xhs_note_type',
    label: '笔记类型',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'video', label: '视频' },
      { value: 'image', label: '图文' },
    ],
  },
  {
    key: 'xhs_publish_time',
    label: '发布时间',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'day', label: '一天内' },
      { value: 'week', label: '一周内' },
      { value: 'half_year', label: '半年内' },
    ],
  },
  {
    key: 'xhs_search_scope',
    label: '搜索范围',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'viewed', label: '已看过' },
      { value: 'unviewed', label: '未看过' },
      { value: 'following', label: '已关注' },
    ],
  },
  {
    key: 'xhs_location',
    label: '位置距离',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'same_city', label: '同城' },
      { value: 'nearby', label: '附近' },
    ],
  },
]

const DY_FILTER_DEFS: {
  key: 'dy_sort_type' | 'dy_publish_time' | 'dy_duration' | 'dy_search_scope' | 'dy_content_type'
  label: string
  defaultValue: string
  options: { value: string; label: string }[]
}[] = [
  {
    key: 'dy_sort_type',
    label: '排序依据',
    defaultValue: '0',
    options: [
      { value: '0', label: '综合排序' },
      { value: '2', label: '最新发布' },
      { value: '1', label: '最多点赞' },
    ],
  },
  {
    key: 'dy_publish_time',
    label: '发布时间',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '1', label: '一天内' },
      { value: '7', label: '一周内' },
      { value: '180', label: '半年内' },
    ],
  },
  {
    key: 'dy_duration',
    label: '视频时长',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'under_1m', label: '1分钟以下' },
      { value: '1_5m', label: '1-5分钟' },
      { value: 'over_5m', label: '5分钟以上' },
    ],
  },
  {
    key: 'dy_search_scope',
    label: '搜索范围',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'following', label: '关注的人' },
      { value: 'viewed', label: '最近看过' },
      { value: 'unviewed', label: '还未看过' },
    ],
  },
  {
    key: 'dy_content_type',
    label: '内容形式',
    defaultValue: 'all',
    options: [
      { value: 'all', label: '不限' },
      { value: 'video', label: '视频' },
      { value: 'image', label: '图文' },
    ],
  },
]

const XY_SORT_OPTIONS = [
  { value: 'default', label: '综合' },
  { value: 'price_drop', label: '新降价' },
  { value: 'latest', label: '新发布' },
  { value: 'price_asc', label: '价格从低到高' },
  { value: 'price_desc', label: '价格从高到低' },
]

const XY_QUICK_TAGS = [
  '个人闲置',
  '验货宝',
  '验号担保',
  '包邮',
  '超赞鱼小铺',
  '全新',
  '严选',
  '转卖',
]

const BOSS_FILTER_DEFS: {
  key:
    | 'boss_city'
    | 'boss_job_type'
    | 'boss_salary'
    | 'boss_experience'
    | 'boss_degree'
    | 'boss_scale'
    | 'boss_stage'
  label: string
  defaultValue: string
  options: { value: string; label: string }[]
}[] = [
  {
    key: 'boss_city',
    label: '城市',
    defaultValue: '100010000',
    options: [
      { value: '100010000', label: '全国' },
      { value: '101010100', label: '北京' },
      { value: '101020100', label: '上海' },
      { value: '101280100', label: '广州' },
      { value: '101280600', label: '深圳' },
      { value: '101210100', label: '杭州' },
      { value: '101110100', label: '西安' },
      { value: '101270100', label: '成都' },
      { value: '101200100', label: '武汉' },
      { value: '101190400', label: '苏州' },
      { value: '101250100', label: '长沙' },
      { value: '101040100', label: '重庆' },
      { value: '101030100', label: '天津' },
      { value: '101230200', label: '厦门' },
      { value: '101180100', label: '郑州' },
    ],
  },
  {
    key: 'boss_job_type',
    label: '求职类型',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '1901', label: '全职' },
      { value: '1903', label: '兼职' },
    ],
  },
  {
    key: 'boss_salary',
    label: '薪资待遇',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '402', label: '3K以下' },
      { value: '403', label: '3-5K' },
      { value: '404', label: '5-10K' },
      { value: '405', label: '10-20K' },
      { value: '406', label: '20-50K' },
      { value: '407', label: '50K以上' },
    ],
  },
  {
    key: 'boss_experience',
    label: '工作经验',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '108', label: '在校生' },
      { value: '102', label: '应届生' },
      { value: '101', label: '经验不限' },
      { value: '103', label: '1年以内' },
      { value: '104', label: '1-3年' },
      { value: '105', label: '3-5年' },
      { value: '106', label: '5-10年' },
      { value: '107', label: '10年以上' },
    ],
  },
  {
    key: 'boss_degree',
    label: '学历要求',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '209', label: '初中及以下' },
      { value: '208', label: '中专/中技' },
      { value: '206', label: '高中' },
      { value: '202', label: '大专' },
      { value: '203', label: '本科' },
      { value: '204', label: '硕士' },
      { value: '205', label: '博士' },
    ],
  },
  {
    key: 'boss_scale',
    label: '公司规模',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '301', label: '0-20人' },
      { value: '302', label: '20-99人' },
      { value: '303', label: '100-499人' },
      { value: '304', label: '500-999人' },
      { value: '305', label: '1000-9999人' },
      { value: '306', label: '10000人以上' },
    ],
  },
  {
    key: 'boss_stage',
    label: '融资阶段',
    defaultValue: '0',
    options: [
      { value: '0', label: '不限' },
      { value: '801', label: '未融资' },
      { value: '802', label: '天使轮' },
      { value: '803', label: 'A轮' },
      { value: '804', label: 'B轮' },
      { value: '805', label: 'C轮' },
      { value: '806', label: 'D轮及以上' },
      { value: '807', label: '已上市' },
      { value: '808', label: '不需要融资' },
    ],
  },
]

export function CrawlerConfigPanel() {
  const { t } = useTranslation('config')
  const [showParams, setShowParams] = useState(false)
  const [keywordDraft, setKeywordDraft] = useState('')

  const config = useCrawlerStore((state) => state.config)
  const updateConfig = useCrawlerStore((state) => state.updateConfig)
  const runningCount = useCrawlerStore((state) => state.runningCount)
  const queuedCount = useCrawlerStore((state) => state.queuedCount)

  const { data: options } = useConfigOptions()
  const { mutate: startCrawler, isPending: isStarting } = useStartCrawler()
  const { mutate: stopCrawler, isPending: isStopping } = useStopCrawler()

  const runningPlatforms = useCrawlerStore((state) => state.runningPlatforms)
  const selectedPlatform = config.platform || config.platforms?.[0] || 'xhs'
  const isPlatformRunning = runningPlatforms.includes(selectedPlatform)
  const hasActiveTasks = runningCount > 0 || queuedCount > 0
  const isDisabled = false
  const isBusy = isStarting || isStopping
  const isApiOnly = selectedPlatform === 'appstore'
  const isDualEngine = selectedPlatform === 'xhs' || selectedPlatform === 'dy'
  const hasOnlyNative = ['ks', 'bili', 'wb', 'tieba', 'zhihu'].includes(selectedPlatform)
  const hasOnlyEgoLite = !isApiOnly && !isDualEngine && !hasOnlyNative
  const effectiveEngine = isApiOnly
    ? 'api'
    : hasOnlyNative
      ? 'native'
      : hasOnlyEgoLite
        ? 'ego_lite'
        : config.engine || 'ego_lite'

  const keywords = config.keywords
    ? config.keywords.split(',').map((k) => k.trim()).filter(Boolean)
    : []

  const handleKeywordKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      const trimmed = keywordDraft.trim()
      if (trimmed && !keywords.includes(trimmed)) {
        updateConfig({ keywords: [...keywords, trimmed].join(',') })
        setKeywordDraft('')
      }
    }
  }

  const removeKeyword = (target: string) => {
    updateConfig({ keywords: keywords.filter((k) => k !== target).join(',') })
  }

  const handleSubmit = () => {
    let nextConfig = config
    if (config.crawler_type === 'search') {
      const draftItems = keywordDraft
        .split(/[,，]/)
        .map((k) => k.trim())
        .filter(Boolean)
      const merged = [...keywords]
      for (const item of draftItems) {
        if (!merged.includes(item)) merged.push(item)
      }
      if (merged.length === 0) {
        toast.warning('请先输入搜索关键词')
        return
      }
      const joined = merged.join(',')
      if (joined !== config.keywords) {
        nextConfig = { ...config, keywords: joined }
        updateConfig({ keywords: joined })
      }
      if (keywordDraft.trim()) {
        setKeywordDraft('')
      }
    } else if (config.crawler_type === 'detail' && !(config.specified_ids || '').trim()) {
      toast.warning('请先输入目标 ID 或链接')
      return
    }
    startCrawler(nextConfig)
  }

  const commentSummary = config.enable_comments
    ? config.enable_sub_comments
      ? '含一/二级评论'
      : '仅一级评论'
    : '不采评论'

  const activeXhsFilterLabels =
    selectedPlatform === 'xhs' && config.crawler_type === 'search'
      ? XHS_FILTER_DEFS.map((def) => {
          const val = config[def.key] || def.defaultValue
          if (val === def.defaultValue) return null
          return def.options.find((o) => o.value === val)?.label || val
        }).filter((v): v is string => Boolean(v))
      : []

  const activeDyFilterLabels =
    selectedPlatform === 'dy' && config.crawler_type === 'search'
      ? DY_FILTER_DEFS.map((def) => {
          const val = config[def.key] || def.defaultValue
          if (val === def.defaultValue) return null
          return def.options.find((o) => o.value === val)?.label || val
        }).filter((v): v is string => Boolean(v))
      : []

  const DELAY_PRESETS = [
    { key: 'fast', label: '极速 (0.5–1.5s)', min: 0.5, max: 1.5 },
    { key: 'balanced', label: '均衡防风控 (3–8s)', min: 3, max: 8 },
    { key: 'steady', label: '稳健低频 (6–12s)', min: 6, max: 12 },
    { key: 'slow', label: '超稳慢速 (10–20s)', min: 10, max: 20 },
  ]
  const currentDelayMin = config.min_delay_sec ?? 3
  const currentDelayMax = config.max_delay_sec ?? 8
  const currentDelayPreset =
    DELAY_PRESETS.find((p) => p.min === currentDelayMin && p.max === currentDelayMax)?.key || 'balanced'

  const summaryParts = [
    effectiveEngine === 'api'
      ? 'API 直连'
      : effectiveEngine === 'ego_lite'
        ? 'ego-lite 混合'
        : '原生引擎',
    `采集 ${config.max_notes_count || 20} 条`,
    `间隔 ${currentDelayMin}-${currentDelayMax}s`,
    `${SAVE_LABELS[config.save_option] || config.save_option.toUpperCase()} 保存`,
    LOGIN_LABELS[config.login_type] || config.login_type,
    commentSummary,
    config.enable_media ? '下载媒体' : '不下载媒体',
    ...(activeXhsFilterLabels.length > 0 ? [`小红书筛选:${activeXhsFilterLabels.join('/')}`] : []),
    ...(activeDyFilterLabels.length > 0 ? [`抖音筛选:${activeDyFilterLabels.join('/')}`] : []),
  ]

  return (
    <section className="rounded-xl bg-cyber-bg-panel border border-cyber-border-subtle px-4 py-3 space-y-2.5 shadow-sm">
      {/* Level 1: Segmented Mode Switcher + Engine Switcher + Active Keywords */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center p-0.5 rounded-lg bg-cyber-bg-secondary border border-cyber-border-subtle">
            {(options?.crawler_types || []).map((type) => {
              const active = config.crawler_type === type.value
              return (
                <button
                  key={type.value}
                  type="button"
                  disabled={isDisabled}
                  onClick={() => updateConfig({ crawler_type: type.value })}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                    active
                      ? 'bg-cyber-bg-panel text-cyber-text-primary shadow-sm'
                      : 'text-cyber-text-secondary hover:text-cyber-text-primary'
                  } disabled:opacity-50`}
                >
                  {CRAWLER_MODE_LABELS[type.value] || type.label}
                </button>
              )
            })}
          </div>

          {isDualEngine ? (
            <div className="inline-flex items-center p-0.5 rounded-lg bg-cyber-bg-secondary border border-cyber-border-subtle">
              {[
                { value: 'native', label: '原生引擎' },
                { value: 'ego_lite', label: 'ego-lite 混合' },
              ].map((eng) => {
                const active = effectiveEngine === eng.value
                return (
                  <button
                    key={eng.value}
                    type="button"
                    onClick={() => updateConfig({ engine: eng.value as 'native' | 'ego_lite' })}
                    className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                      active
                        ? 'bg-cyber-bg-panel text-cyber-neon-cyan shadow-sm'
                        : 'text-cyber-text-secondary hover:text-cyber-text-primary'
                    }`}
                  >
                    {eng.label}
                  </button>
                )
              })}
            </div>
          ) : (
            <span
              className="inline-flex items-center px-2.5 py-1 rounded-lg bg-cyber-bg-secondary border border-cyber-border-subtle text-xs font-medium text-cyber-neon-cyan select-none"
              title="当前平台已锁定默认采集引擎"
            >
              {effectiveEngine === 'api'
                ? 'API 直连'
                : effectiveEngine === 'ego_lite'
                  ? 'ego-lite 混合'
                  : '原生引擎'}
            </span>
          )}
        </div>

        {config.crawler_type === 'search' && keywords.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {keywords.map((kw) => (
              <span
                key={kw}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-cyber-neon-cyan/10 border border-cyber-neon-cyan/30 text-cyber-neon-cyan text-[11px] font-mono"
              >
                {kw}
                {!isDisabled && (
                  <button
                    type="button"
                    onClick={() => removeKeyword(kw)}
                    className="hover:text-cyber-neon-pink transition-colors"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Level 2: Focal Command Input + Primary CTA */}
      <div className="flex items-center gap-2.5">
        {config.crawler_type === 'search' && (
          <Input
            value={keywordDraft}
            onChange={(e) => setKeywordDraft(e.target.value)}
            onKeyDown={handleKeywordKeyDown}
            disabled={isDisabled}
            placeholder="输入搜索关键词，按回车添加..."
            className="h-10 text-sm flex-1 bg-cyber-bg-primary border-cyber-border-DEFAULT focus-visible:border-cyber-neon-cyan"
          />
        )}

        {config.crawler_type === 'detail' && (
          <Input
            value={config.specified_ids}
            onChange={(e) => updateConfig({ specified_ids: e.target.value })}
            disabled={isDisabled}
            placeholder={
              selectedPlatform === 'appstore'
                ? '输入 App ID 或 App Store 链接（多个用逗号分隔，如 1232780281）'
                : selectedPlatform === 'cws'
                  ? '输入 Chrome 扩展 ID 或商店链接（多个用逗号分隔，如 knheggckgoiihginacbkhaalnibhilkk）'
                  : selectedPlatform === 'g2'
                    ? '输入 G2 产品链接或 slug（多个用逗号分隔，如 https://www.g2.com/products/notion/reviews）'
                    : t(`field.specifiedIdsPlaceholder.${config.platform}`, t('field.specifiedIdsPlaceholder.default'))
            }
            className="h-10 text-sm font-mono flex-1 bg-cyber-bg-primary border-cyber-border-DEFAULT"
          />
        )}

        {config.crawler_type === 'creator' && (
          <Input
            value={config.creator_ids}
            onChange={(e) => updateConfig({ creator_ids: e.target.value })}
            disabled={isDisabled}
            placeholder={t(`field.creatorIdsPlaceholder.${config.platform}`, t('field.creatorIdsPlaceholder.default'))}
            className="h-10 text-sm font-mono flex-1 bg-cyber-bg-primary border-cyber-border-DEFAULT"
          />
        )}

        <Button
          onClick={handleSubmit}
          disabled={isBusy}
          className="h-10 px-5 bg-cyan-600 hover:bg-cyan-700 text-white font-medium text-sm rounded-lg flex-shrink-0"
        >
          <Play className="w-4 h-4 mr-1.5" />
          {isStarting
            ? t('button.initiating')
            : isPlatformRunning
              ? '加入队列'
              : '提交任务'}
        </Button>

        {hasActiveTasks && (
          <Button
            onClick={() => stopCrawler(undefined)}
            disabled={isBusy}
            variant="outline"
            className="h-10 px-3.5 border-rose-500/40 text-rose-400 hover:bg-rose-500/10 text-sm rounded-lg flex-shrink-0"
          >
            <Square className="w-3.5 h-3.5 mr-1.5" />
            全部停止
          </Button>
        )}
      </div>

      {/* Level 3: One-line Strategy Summary + Collapsible Settings */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
        <div className="flex flex-wrap items-center gap-2 text-cyber-text-secondary">
          <span className="text-cyber-text-muted">当前策略：</span>
          <span className="font-mono text-[11px] text-cyber-text-primary">
            {summaryParts.join(' · ')}
          </span>
        </div>

        <button
          type="button"
          onClick={() => setShowParams((v) => !v)}
          className="inline-flex items-center gap-1 text-xs text-cyber-neon-cyan hover:underline"
        >
          <SlidersHorizontal className="w-3.5 h-3.5" />
          修改参数
          {showParams ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {/* Collapsible Parameter Drawer */}
      {showParams && (
        <div className="pt-3 border-t border-cyber-border-subtle grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <div className="space-y-1">
            <Label className="text-[11px] text-cyber-text-secondary">{t('field.saveFormat')}</Label>
            <Select
              value={config.save_option}
              onValueChange={(value) => updateConfig({ save_option: value })}
              disabled={isDisabled}
            >
              <SelectTrigger className="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(options?.save_options || []).map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-[11px] text-cyber-text-secondary">{t('field.loginMethod')}</Label>
            <Select
              value={config.login_type}
              onValueChange={(value) => updateConfig({ login_type: value })}
              disabled={isDisabled}
            >
              <SelectTrigger className="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(options?.login_types || []).map((type) => (
                  <SelectItem key={type.value} value={type.value}>
                    {type.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1">
            <Label className="text-[11px] text-cyber-text-secondary">采集数量 (条)</Label>
            <Input
              type="number"
              min={1}
              max={500}
              value={config.max_notes_count ?? 20}
              onChange={(e) => {
                const parsed = parseInt(e.target.value, 10)
                updateConfig({
                  max_notes_count: Number.isFinite(parsed) ? Math.min(500, Math.max(1, parsed)) : 20,
                })
              }}
              disabled={isDisabled}
              className="h-8 text-xs"
            />
          </div>

          <div className="space-y-1">
            <Label className="text-[11px] text-cyber-text-secondary">采集间隔</Label>
            <Select
              value={currentDelayPreset}
              onValueChange={(value) => {
                const preset = DELAY_PRESETS.find((p) => p.key === value) || DELAY_PRESETS[1]
                updateConfig({ min_delay_sec: preset.min, max_delay_sec: preset.max })
              }}
              disabled={isDisabled}
            >
              <SelectTrigger className="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {DELAY_PRESETS.map((p) => (
                  <SelectItem key={p.key} value={p.key}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex flex-wrap items-center gap-3 md:pt-5">
            <label className="flex items-center gap-1.5 cursor-pointer text-xs text-cyber-text-primary">
              <Checkbox
                checked={config.enable_comments}
                onCheckedChange={(checked) => {
                  const isChecked = checked === true
                  updateConfig({
                    enable_comments: isChecked,
                    enable_sub_comments: isChecked ? config.enable_sub_comments : false,
                  })
                }}
                disabled={isDisabled}
              />
              {t('field.commentExtraction')}
            </label>

            <label className="flex items-center gap-1.5 cursor-pointer text-xs text-cyber-text-primary">
              <Checkbox
                checked={config.enable_sub_comments}
                onCheckedChange={(checked) => updateConfig({ enable_sub_comments: checked === true })}
                disabled={isDisabled || !config.enable_comments}
              />
              {t('field.subComments')}
            </label>

            <label className="flex items-center gap-1.5 cursor-pointer text-xs text-cyber-text-primary">
              <Checkbox
                checked={config.enable_media}
                onCheckedChange={(checked) => updateConfig({ enable_media: checked === true })}
                disabled={isDisabled}
              />
              {t('field.downloadMedia')}
            </label>

            <label className="flex items-center gap-1.5 cursor-pointer text-xs text-cyber-text-primary">
              <Checkbox
                checked={config.headless}
                onCheckedChange={(checked) => updateConfig({ headless: checked === true })}
                disabled={isDisabled}
              />
              {t('field.headlessMode')}
            </label>
          </div>

          {selectedPlatform === 'xhs' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-5 gap-3">
              {XHS_FILTER_DEFS.map((def) => (
                <div key={def.key} className="space-y-1">
                  <Label className="text-[11px] text-cyber-text-secondary">
                    小红书 · {def.label}
                  </Label>
                  <Select
                    value={config[def.key] || def.defaultValue}
                    onValueChange={(value) => updateConfig({ [def.key]: value })}
                    disabled={isDisabled}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {def.options.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>
          )}

          {selectedPlatform === 'dy' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-5 gap-3">
              {DY_FILTER_DEFS.map((def) => (
                <div key={def.key} className="space-y-1">
                  <Label className="text-[11px] text-cyber-text-secondary">
                    抖音 · {def.label}
                  </Label>
                  <Select
                    value={config[def.key] || def.defaultValue}
                    onValueChange={(value) => updateConfig({ [def.key]: value })}
                    disabled={isDisabled}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {def.options.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>
          )}

          {selectedPlatform === 'xy' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 space-y-2.5">
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                <div className="space-y-1">
                  <Label className="text-[11px] text-cyber-text-secondary">
                    闲鱼 · 排序依据
                  </Label>
                  <Select
                    value={config.xy_sort_type || 'default'}
                    onValueChange={(value) => updateConfig({ xy_sort_type: value })}
                    disabled={isDisabled}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {XY_SORT_OPTIONS.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1 md:col-span-2">
                  <Label className="text-[11px] text-cyber-text-secondary">
                    闲鱼 · 价格区间（元）
                  </Label>
                  <div className="flex items-center gap-2">
                    <Input
                      type="number"
                      min={0}
                      placeholder="最低价"
                      value={config.xy_price_min || ''}
                      onChange={(e) => updateConfig({ xy_price_min: e.target.value })}
                      disabled={isDisabled}
                      className="h-8 text-xs"
                    />
                    <span className="text-xs text-cyber-text-secondary">-</span>
                    <Input
                      type="number"
                      min={0}
                      placeholder="最高价"
                      value={config.xy_price_max || ''}
                      onChange={(e) => updateConfig({ xy_price_max: e.target.value })}
                      disabled={isDisabled}
                      className="h-8 text-xs"
                    />
                  </div>
                </div>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">
                  闲鱼 · 快捷标签（可多选）
                </Label>
                <div className="flex flex-wrap gap-1.5">
                  {XY_QUICK_TAGS.map((tag) => {
                    const currentTags = (config.xy_quick_tags || '')
                      .split(',')
                      .map((t) => t.trim())
                      .filter(Boolean)
                    const active = currentTags.includes(tag)
                    return (
                      <button
                        key={tag}
                        type="button"
                        disabled={isDisabled}
                        onClick={() => {
                          const next = active
                            ? currentTags.filter((t) => t !== tag)
                            : [...currentTags, tag]
                          updateConfig({ xy_quick_tags: next.join(',') })
                        }}
                        className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                          active
                            ? 'bg-cyber-neon-cyan/15 border-cyber-neon-cyan/50 text-cyber-neon-cyan'
                            : 'bg-cyber-bg-secondary border-cyber-border-subtle text-cyber-text-secondary hover:text-cyber-text-primary'
                        }`}
                      >
                        {tag}
                      </button>
                    )
                  })}
                </div>
              </div>
            </div>
          )}

          {selectedPlatform === 'boss' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-4 gap-3">
              {BOSS_FILTER_DEFS.map((def) => (
                <div key={def.key} className="space-y-1">
                  <Label className="text-[11px] text-cyber-text-secondary">
                    BOSS直聘 · {def.label}
                  </Label>
                  <Select
                    value={config[def.key] || def.defaultValue}
                    onValueChange={(value) => updateConfig({ [def.key]: value })}
                    disabled={isDisabled}
                  >
                    <SelectTrigger className="h-8 text-xs">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {def.options.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
            </div>
          )}

          {selectedPlatform === 'x' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-6 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 排序分类</Label>
                <Select
                  value={config.x_sort_tab || 'top'}
                  onValueChange={(value) => updateConfig({ x_sort_tab: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="top">热门 (Top)</SelectItem>
                    <SelectItem value="live">最新 (Latest)</SelectItem>
                    <SelectItem value="image">图片 (Media)</SelectItem>
                    <SelectItem value="video">视频 (Video)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 语言</Label>
                <Select
                  value={config.x_lang || 'all'}
                  onValueChange={(value) => updateConfig({ x_lang: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">不限</SelectItem>
                    <SelectItem value="zh">中文 (zh)</SelectItem>
                    <SelectItem value="en">英文 (en)</SelectItem>
                    <SelectItem value="ja">日文 (ja)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 最低点赞</Label>
                <Input
                  type="number"
                  min={0}
                  placeholder="0"
                  value={config.x_min_faves || ''}
                  onChange={(e) => updateConfig({ x_min_faves: parseInt(e.target.value, 10) || 0 })}
                  disabled={isDisabled}
                  className="h-8 text-xs"
                />
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 最低转发</Label>
                <Input
                  type="number"
                  min={0}
                  placeholder="0"
                  value={config.x_min_retweets || ''}
                  onChange={(e) => updateConfig({ x_min_retweets: parseInt(e.target.value, 10) || 0 })}
                  disabled={isDisabled}
                  className="h-8 text-xs"
                />
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 起始日期</Label>
                <Input
                  type="date"
                  value={config.x_since || ''}
                  onChange={(e) => updateConfig({ x_since: e.target.value })}
                  disabled={isDisabled}
                  className="h-8 text-xs"
                />
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">X · 截止日期</Label>
                <Input
                  type="date"
                  value={config.x_until || ''}
                  onChange={(e) => updateConfig({ x_until: e.target.value })}
                  disabled={isDisabled}
                  className="h-8 text-xs"
                />
              </div>
            </div>
          )}

          {selectedPlatform === 'reddit' && config.crawler_type === 'search' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Reddit · 排序方式</Label>
                <Select
                  value={config.reddit_sort || 'relevance'}
                  onValueChange={(value) => updateConfig({ reddit_sort: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="relevance">相关性 (Relevance)</SelectItem>
                    <SelectItem value="hot">热门 (Hot)</SelectItem>
                    <SelectItem value="top">最多赞 (Top)</SelectItem>
                    <SelectItem value="new">最新 (New)</SelectItem>
                    <SelectItem value="comments">最多评论 (Comments)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Reddit · 时间范围</Label>
                <Select
                  value={config.reddit_time_range || 'all'}
                  onValueChange={(value) => updateConfig({ reddit_time_range: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">不限 (All Time)</SelectItem>
                    <SelectItem value="hour">1小时内 (Past Hour)</SelectItem>
                    <SelectItem value="day">24小时内 (24 Hours)</SelectItem>
                    <SelectItem value="week">一周内 (Past Week)</SelectItem>
                    <SelectItem value="month">一月内 (Past Month)</SelectItem>
                    <SelectItem value="year">一年内 (Past Year)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Reddit · 限定社区 (可选)</Label>
                <Input
                  placeholder="如 ArtificialInteligence"
                  value={config.reddit_subreddit || ''}
                  onChange={(e) => updateConfig({ reddit_subreddit: e.target.value })}
                  disabled={isDisabled}
                  className="h-8 text-xs"
                />
              </div>
            </div>
          )}

          {selectedPlatform === 'appstore' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-4 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">App Store · 国家/地区</Label>
                <Select
                  value={config.appstore_country || 'us'}
                  onValueChange={(value) => updateConfig({ appstore_country: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="us">美国 (US)</SelectItem>
                    <SelectItem value="cn">中国大陆 (CN)</SelectItem>
                    <SelectItem value="gb">英国 (GB)</SelectItem>
                    <SelectItem value="jp">日本 (JP)</SelectItem>
                    <SelectItem value="tw">中国台湾 (TW)</SelectItem>
                    <SelectItem value="hk">中国香港 (HK)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">App Store · 星级筛选</Label>
                <Select
                  value={config.appstore_rating || '1_3'}
                  onValueChange={(value) => updateConfig({ appstore_rating: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="1_3">1–3 星差评 (推荐)</SelectItem>
                    <SelectItem value="1_2">1–2 星极差评</SelectItem>
                    <SelectItem value="1">仅 1 星差评</SelectItem>
                    <SelectItem value="all">全部星级 (1–5 星)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">App Store · 排序方式</Label>
                <Select
                  value={config.appstore_sort || 'mostrecent'}
                  onValueChange={(value) => updateConfig({ appstore_sort: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="mostrecent">最新评论 (Most Recent)</SelectItem>
                    <SelectItem value="mosthelpful">最有帮助 (Most Helpful)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">App Store · 短评过滤</Label>
                <Select
                  value={String(config.appstore_min_len ?? 10)}
                  onValueChange={(value) => updateConfig({ appstore_min_len: Number(value) })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="10">过滤短评 (&gt;= 10 字符)</SelectItem>
                    <SelectItem value="25">仅保留详尽反馈 (&gt;= 25 字符)</SelectItem>
                    <SelectItem value="0">不过滤长度</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          )}

          {selectedPlatform === 'g2' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 星级筛选</Label>
                <Select
                  value={config.g2_rating || '1_3'}
                  onValueChange={(value) => updateConfig({ g2_rating: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="1_3">1–3 星差评 (推荐)</SelectItem>
                    <SelectItem value="1_2">1–2 星极差评</SelectItem>
                    <SelectItem value="1">仅 1 星差评</SelectItem>
                    <SelectItem value="all">全部星级 (1–5 星)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 排序方式</Label>
                <Select
                  value={config.g2_sort || 'most_recent'}
                  onValueChange={(value) => updateConfig({ g2_sort: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="most_recent">最新评测 (Most Recent)</SelectItem>
                    <SelectItem value="most_helpful">最有帮助 (Most Helpful)</SelectItem>
                    <SelectItem value="g2_default">默认排序 (G2 Default)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 短评过滤</Label>
                <Select
                  value={String(config.g2_min_len ?? 10)}
                  onValueChange={(value) => updateConfig({ g2_min_len: Number(value) })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="10">过滤短评 (&gt;= 10 字符)</SelectItem>
                    <SelectItem value="25">仅保留详尽反馈 (&gt;= 25 字符)</SelectItem>
                    <SelectItem value="0">不过滤长度</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          )}

          {selectedPlatform === 'cws' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-4 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Chrome 商店 · 语言</Label>
                <Select
                  value={config.cws_lang || 'en'}
                  onValueChange={(value) => updateConfig({ cws_lang: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="en">英文 (English)</SelectItem>
                    <SelectItem value="zh-CN">简体中文 (zh-CN)</SelectItem>
                    <SelectItem value="ja">日文 (ja)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Chrome 商店 · 星级筛选</Label>
                <Select
                  value={config.cws_rating || '1_3'}
                  onValueChange={(value) => updateConfig({ cws_rating: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="1_3">1–3 星差评 (推荐)</SelectItem>
                    <SelectItem value="1_2">1–2 星极差评</SelectItem>
                    <SelectItem value="1">仅 1 星差评</SelectItem>
                    <SelectItem value="all">全部星级 (1–5 星)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Chrome 商店 · 排序方式</Label>
                <Select
                  value={config.cws_sort || 'recent'}
                  onValueChange={(value) => updateConfig({ cws_sort: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="recent">最新评论 (Recent)</SelectItem>
                    <SelectItem value="mosthelpful">最有帮助 (Most Helpful)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">Chrome 商店 · 短评过滤</Label>
                <Select
                  value={String(config.cws_min_len ?? 10)}
                  onValueChange={(value) => updateConfig({ cws_min_len: Number(value) })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="10">过滤短评 (&gt;= 10 字符)</SelectItem>
                    <SelectItem value="25">仅保留详尽反馈 (&gt;= 25 字符)</SelectItem>
                    <SelectItem value="0">不过滤长度</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          )}

          {selectedPlatform === 'g2' && (
            <div className="md:col-span-4 pt-2 border-t border-cyber-border-subtle/60 grid grid-cols-2 md:grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 星级筛选</Label>
                <Select
                  value={config.g2_rating || '1_3'}
                  onValueChange={(value) => updateConfig({ g2_rating: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="1_3">1–3 星差评 (推荐)</SelectItem>
                    <SelectItem value="1_2">1–2 星极差评</SelectItem>
                    <SelectItem value="1">仅 1 星差评</SelectItem>
                    <SelectItem value="all">全部星级 (1–5 星)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 排序方式</Label>
                <Select
                  value={config.g2_sort || 'most_recent'}
                  onValueChange={(value) => updateConfig({ g2_sort: value })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="most_recent">最新评测 (Most Recent)</SelectItem>
                    <SelectItem value="most_helpful">最有帮助 (Most Helpful)</SelectItem>
                    <SelectItem value="g2_default">默认排序 (G2 Default)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1">
                <Label className="text-[11px] text-cyber-text-secondary">G2 · 短评过滤</Label>
                <Select
                  value={String(config.g2_min_len ?? 10)}
                  onValueChange={(value) => updateConfig({ g2_min_len: Number(value) })}
                  disabled={isDisabled}
                >
                  <SelectTrigger className="h-8 text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="10">过滤短评 (&gt;= 10 字符)</SelectItem>
                    <SelectItem value="25">仅保留详尽反馈 (&gt;= 25 字符)</SelectItem>
                    <SelectItem value="0">不过滤长度</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          )}

          {config.login_type === 'cookie' && (
            <div className="space-y-1 md:col-span-4">
              <Label className="text-[11px] text-cyber-text-secondary">{t('field.cookies')}</Label>
              <Input
                value={config.cookies}
                onChange={(e) => updateConfig({ cookies: e.target.value })}
                disabled={isDisabled}
                placeholder={t('field.cookiesPlaceholder')}
                className="h-8 text-xs font-mono"
              />
            </div>
          )}

          {config.crawler_type === 'detail' && (
            <div className="md:col-span-4">
              <ParsedIdList
                value={config.specified_ids}
                platform={config.platform}
                type="detail"
                disabled={isDisabled}
              />
            </div>
          )}

          {config.crawler_type === 'creator' && (
            <div className="md:col-span-4">
              <ParsedIdList
                value={config.creator_ids}
                platform={config.platform}
                type="creator"
                disabled={isDisabled}
              />
            </div>
          )}
        </div>
      )}
    </section>
  )
}
