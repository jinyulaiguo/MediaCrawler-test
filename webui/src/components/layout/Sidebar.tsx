import { Bug, Check } from 'lucide-react'
import { useCrawlerStore } from '@/store/crawlerStore'
import { useCrawlerStatus, usePlatforms } from '@/hooks/useCrawler'

interface SidebarProps {
  onShowDisclaimer?: () => void
}

const PLATFORM_LABELS: Record<string, string> = {
  xhs: '小红书',
  dy: '抖音',
  ks: '快手',
  bili: 'B站',
  wb: '微博',
  tieba: '贴吧',
  zhihu: '知乎',
}

export function Sidebar(_props: SidebarProps) {
  const status = useCrawlerStore((state) => state.status)
  const runningCount = useCrawlerStore((state) => state.runningCount)
  const queuedCount = useCrawlerStore((state) => state.queuedCount)
  const runningPlatforms = useCrawlerStore((state) => state.runningPlatforms)
  const config = useCrawlerStore((state) => state.config)
  const togglePlatform = useCrawlerStore((state) => state.togglePlatform)
  const updateConfig = useCrawlerStore((state) => state.updateConfig)
  const { data: platforms } = usePlatforms()

  // Poll status
  useCrawlerStatus()

  const selectedPlatforms = config.platforms?.length ? config.platforms : [config.platform]
  const allValues = (platforms || []).map((p) => p.value)
  const allSelected = allValues.length > 0 && allValues.every((v) => selectedPlatforms.includes(v))
  const isRunning = status === 'running' || runningCount > 0

  const handleToggleAll = () => {
    if (!allValues.length) return
    if (allSelected) {
      updateConfig({ platforms: ['xhs'], platform: 'xhs' })
    } else {
      updateConfig({ platforms: allValues, platform: allValues[0] })
    }
  }

  return (
    <header className="h-12 flex-shrink-0 bg-cyber-bg-panel/90 backdrop-blur border-b border-cyber-border-subtle relative z-10">
      <div className="h-full px-4 flex items-center justify-between gap-4">
        {/* Left: Brand + Status Dot */}
        <div className="flex items-center gap-2.5 flex-shrink-0">
          <Bug className="w-4 h-4 text-cyber-neon-cyan" />
          <span className="font-semibold text-cyber-text-primary tracking-tight text-sm">
            MediaCrawler
          </span>
          <span
            className={`inline-flex items-center gap-1.5 text-[11px] font-mono px-2 py-0.5 rounded-full border ${
              isRunning
                ? 'border-cyber-neon-green/40 bg-cyber-neon-green/10 text-cyber-neon-green'
                : 'border-cyber-border-subtle bg-cyber-bg-secondary text-cyber-text-muted'
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                isRunning ? 'bg-cyber-neon-green animate-pulse' : 'bg-cyber-text-muted'
              }`}
            />
            {isRunning
              ? `运行中 ${runningCount}${queuedCount > 0 ? ` · 排队 ${queuedCount}` : ''}`
              : '待命'}
          </span>
        </div>

        {/* Center: Multi-Select Platform Tabs */}
        <nav
          aria-label="采集平台多选"
          className="flex items-center gap-1 overflow-x-auto no-scrollbar py-1"
        >
          {(platforms || []).map((p) => {
            const active = selectedPlatforms.includes(p.value)
            const platRunning = runningPlatforms.includes(p.value)
            return (
              <button
                key={p.value}
                type="button"
                onClick={() => togglePlatform(p.value)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-cyber-neon-cyan/15 text-cyber-neon-cyan border border-cyber-neon-cyan/40'
                    : 'text-cyber-text-secondary hover:text-cyber-text-primary hover:bg-cyber-bg-secondary border border-transparent'
                }`}
              >
                {platRunning && (
                  <span className="w-1.5 h-1.5 rounded-full bg-cyber-neon-green animate-pulse" />
                )}
                <span>{PLATFORM_LABELS[p.value] || p.label}</span>
                {active && <Check className="w-3 h-3 opacity-80" />}
              </button>
            )
          })}
          {allValues.length > 1 && (
            <button
              type="button"
              onClick={handleToggleAll}
              className="ml-1 px-2 py-1 rounded-md text-[11px] font-mono text-cyber-text-muted hover:text-cyber-text-primary hover:bg-cyber-bg-secondary border border-cyber-border-subtle whitespace-nowrap"
            >
              {allSelected ? '仅小红书' : '全选'}
            </button>
          )}
        </nav>

        {/* Right summary */}
        <div className="hidden md:flex items-center justify-end w-[160px] flex-shrink-0 text-[11px] font-mono text-cyber-text-muted">
          已选 {selectedPlatforms.length} 个平台
        </div>
      </div>
    </header>
  )
}
