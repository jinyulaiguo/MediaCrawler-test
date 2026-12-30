import { useState, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { FolderOpen, RefreshCw, BarChart3 } from 'lucide-react'
import { dataApi } from '@/lib/api'
import { FileCard } from './FileCard'
import { BossInsightsPanel } from './BossInsightsPanel'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'

// 从文件名提取类别（兼容 {mode}_{topic}_{itemType}_{date} 与 {mode}_{itemType}_{date}）
function extractCategory(filename: string): string {
  const knownTypes = ['comments', 'creators', 'videos', 'contents', 'notes', 'contacts', 'dynamics']
  for (const itemType of knownTypes) {
    if (filename.includes(`_${itemType}_`)) {
      const prefix = filename.startsWith('creator_') ? 'creator' : 'search'
      return `${prefix}_${itemType}`
    }
  }
  const match = filename.match(/^(search_\w+?)_/)
  if (match) {
    return match[1]
  }
  const parts = filename.split('_')
  if (parts.length >= 2) {
    return `${parts[0]}_${parts[1]}`
  }
  return 'other'
}

// 类别显示名称
function getCategoryLabel(category: string): string {
  const labels: Record<string, string> = {
    'search_comments': 'Comments',
    'search_creators': 'Creators',
    'search_videos': 'Videos',
    'search_contents': 'Contents',
    'search_notes': 'Notes',
    'other': 'Other',
  }
  return labels[category] || category.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
}

const PLATFORM_LABELS: Record<string, string> = {
  xhs: '小红书 (xiaohongshu)',
  dy: '抖音 (douyin)',
  ks: '快手 (kuaishou)',
  bili: 'B站 (bilibili)',
  wb: '微博 (weibo)',
  tieba: '贴吧 (tieba)',
  zhihu: '知乎 (zhihu)',
  xy: '闲鱼 (xianyu)',
  boss: 'BOSS直聘 (boss)',
  x: 'X (Twitter)',
  reddit: 'Reddit',
  appstore: 'App Store',
  cws: 'Chrome 商店',
  g2: 'G2',
}

export function DataExplorer() {
  const { t } = useTranslation('data')
  const [viewMode, setViewMode] = useState<'files' | 'boss_insights'>('files')
  const [activePlatform, setActivePlatform] = useState<string>('all')
  const [activeTab, setActiveTab] = useState<string>('all')

  const { data, isLoading, refetch, isRefetching } = useQuery({
    queryKey: ['dataFiles'],
    queryFn: async () => {
      const { data } = await dataApi.getFiles()
      return data.files
    },
  })

  const files = data || []

  // 按平台分组统计
  const { platforms, platformFiles } = useMemo(() => {
    const grouped: Record<string, typeof files> = {}
    files.forEach((file) => {
      const p = file.platform || 'other'
      if (!grouped[p]) grouped[p] = []
      grouped[p].push(file)
    })
    const sorted = Object.keys(grouped).sort((a, b) => grouped[b].length - grouped[a].length)
    return { platforms: sorted, platformFiles: grouped }
  }, [files])

  const filteredByPlatform = activePlatform === 'all' ? files : (platformFiles[activePlatform] || [])

  // 按类别分组文件
  const { categories, groupedFiles } = useMemo(() => {
    const grouped: Record<string, typeof files> = {}

    filteredByPlatform.forEach(file => {
      const category = extractCategory(file.name)
      if (!grouped[category]) {
        grouped[category] = []
      }
      grouped[category].push(file)
    })

    // 按文件数量排序类别
    const sortedCategories = Object.keys(grouped).sort((a, b) =>
      grouped[b].length - grouped[a].length
    )

    return { categories: sortedCategories, groupedFiles: grouped }
  }, [filteredByPlatform])

  // 当前显示的文件
  const displayFiles = activeTab === 'all' ? filteredByPlatform : (groupedFiles[activeTab] || [])

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-mono font-bold text-cyber-neon-cyan glow-text-cyan tracking-wider">
            {t('explorer.title')}
          </h2>
          <Badge variant="default" className="font-mono">
            {t('explorer.records', { count: files.length })}
          </Badge>
          <div className="inline-flex items-center p-0.5 rounded-lg bg-cyber-bg-secondary border border-cyber-border-subtle ml-2">
            <button
              type="button"
              onClick={() => setViewMode('files')}
              className={`px-2.5 py-1 rounded-md text-xs font-mono transition-colors ${
                viewMode === 'files'
                  ? 'bg-cyber-bg-panel text-cyber-neon-cyan shadow-sm'
                  : 'text-cyber-text-secondary hover:text-cyber-text-primary'
              }`}
            >
              文件浏览
            </button>
            <button
              type="button"
              onClick={() => setViewMode('boss_insights')}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-mono transition-colors ${
                viewMode === 'boss_insights'
                  ? 'bg-cyber-bg-panel text-cyber-neon-cyan shadow-sm'
                  : 'text-cyber-text-secondary hover:text-cyber-text-primary'
              }`}
            >
              <BarChart3 className="w-3.5 h-3.5" />
              Boss 招聘洞察
            </button>
          </div>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => refetch()}
          disabled={isRefetching}
          className="font-mono"
        >
          <RefreshCw className={`w-4 h-4 ${isRefetching ? 'animate-spin' : ''}`} />
          {t('explorer.rescan')}
        </Button>
      </div>

      {viewMode === 'boss_insights' ? (
        <div className="flex-1 min-h-0 overflow-y-auto">
          <BossInsightsPanel />
        </div>
      ) : (
        <>
          {/* Platform Filter Tabs */}
          {files.length > 0 && (
        <div className="flex items-center gap-2 mb-3 flex-wrap">
          <span className="text-xs font-mono text-cyber-text-muted">平台:</span>
          <button
            onClick={() => { setActivePlatform('all'); setActiveTab('all') }}
            className={`px-3 py-1 rounded-md text-xs font-mono transition-all ${
              activePlatform === 'all'
                ? 'bg-cyber-neon-cyan text-black font-bold'
                : 'bg-cyber-bg-tertiary text-cyber-text-secondary hover:text-cyber-text-primary border border-cyber-border-subtle'
            }`}
          >
            全部 ({files.length})
          </button>
          {platforms.map((platform) => (
            <button
              key={platform}
              onClick={() => { setActivePlatform(platform); setActiveTab('all') }}
              className={`px-3 py-1 rounded-md text-xs font-mono transition-all ${
                activePlatform === platform
                  ? 'bg-cyber-neon-cyan text-black font-bold'
                  : 'bg-cyber-bg-tertiary text-cyber-text-secondary hover:text-cyber-text-primary border border-cyber-border-subtle'
              }`}
            >
              {PLATFORM_LABELS[platform] || platform} ({platformFiles[platform].length})
            </button>
          ))}
        </div>
      )}

      {/* Category Tabs */}
      {filteredByPlatform.length > 0 && categories.length > 1 && (
        <div className="flex items-center gap-2 mb-4 flex-wrap">
          <span className="text-xs font-mono text-cyber-text-muted">类型:</span>
          <button
            onClick={() => setActiveTab('all')}
            className={`px-3 py-1.5 rounded-md text-xs font-mono transition-all ${
              activeTab === 'all'
                ? 'bg-cyber-neon-cyan text-black font-bold'
                : 'bg-cyber-bg-tertiary text-cyber-text-secondary hover:text-cyber-text-primary border border-cyber-border-subtle hover:border-cyber-neon-cyan/50'
            }`}
          >
            {t('explorer.allCategories')} ({filteredByPlatform.length})
          </button>
          {categories.map(category => (
            <button
              key={category}
              onClick={() => setActiveTab(category)}
              className={`px-3 py-1.5 rounded-md text-xs font-mono transition-all ${
                activeTab === category
                  ? 'bg-cyber-neon-cyan text-black font-bold'
                  : 'bg-cyber-bg-tertiary text-cyber-text-secondary hover:text-cyber-text-primary border border-cyber-border-subtle hover:border-cyber-neon-cyan/50'
              }`}
            >
              {getCategoryLabel(category)} ({groupedFiles[category].length})
            </button>
          ))}
        </div>
      )}

      {/* Content */}
      {isLoading ? (
        <div className="flex-1 flex items-center justify-center">
          <div className="text-cyber-text-muted font-mono animate-pulse">
            {t('explorer.loading')}
          </div>
        </div>
      ) : files.length === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center text-center">
          <div className="relative">
            <FolderOpen className="w-16 h-16 text-cyber-neon-cyan/30 mb-4" />
            <div className="absolute inset-0 blur-xl bg-cyber-neon-cyan/10" />
          </div>
          <h3 className="text-lg font-mono font-medium text-cyber-neon-cyan mb-2">
            {t('explorer.noData')}
          </h3>
          <p className="text-sm text-cyber-text-muted max-w-md font-mono">
            {t('explorer.noDataHint')}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {displayFiles.map((file) => (
            <FileCard key={file.path} file={file} />
          ))}
        </div>
      )}
        </>
      )}
    </div>
  )
}
