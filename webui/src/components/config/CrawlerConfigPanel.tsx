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
  const hasOnlyEgoLite = selectedPlatform === 'xy'
  const hasUnsupportedEgoLite =
    config.engine === 'ego_lite' && !['xhs', 'dy', 'xy'].includes(selectedPlatform)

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

  const summaryParts = [
    config.engine === 'ego_lite' ? 'ego-lite 混合' : '原生引擎',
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

          <div className="inline-flex items-center p-0.5 rounded-lg bg-cyber-bg-secondary border border-cyber-border-subtle">
            {[
              { value: 'native', label: '原生引擎' },
              { value: 'ego_lite', label: 'ego-lite 混合' },
            ].map((eng) => {
              const effectiveEngine = hasOnlyEgoLite ? 'ego_lite' : (config.engine || 'native')
              const active = effectiveEngine === eng.value
              const engDisabled = hasOnlyEgoLite && eng.value === 'native'
              return (
                <button
                  key={eng.value}
                  type="button"
                  disabled={engDisabled}
                  title={engDisabled ? '闲鱼仅支持 ego-lite 引擎' : undefined}
                  onClick={() => updateConfig({ engine: eng.value as 'native' | 'ego_lite' })}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                    active
                      ? 'bg-cyber-bg-panel text-cyber-neon-cyan shadow-sm'
                      : 'text-cyber-text-secondary hover:text-cyber-text-primary'
                  } disabled:opacity-40 disabled:cursor-not-allowed`}
                >
                  {eng.label}
                </button>
              )
            })}
          </div>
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
            placeholder={t(`field.specifiedIdsPlaceholder.${config.platform}`, t('field.specifiedIdsPlaceholder.default'))}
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
          {hasUnsupportedEgoLite && (
            <span className="text-[11px] text-amber-400">
              （提示：非小红书平台 ego-lite 适配器正在排期开发中）
            </span>
          )}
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
            <Label className="text-[11px] text-cyber-text-secondary">{t('field.startPage')}</Label>
            <Input
              type="number"
              min={1}
              value={config.start_page}
              onChange={(e) => updateConfig({ start_page: parseInt(e.target.value) || 1 })}
              disabled={isDisabled}
              className="h-8 text-xs"
            />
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
