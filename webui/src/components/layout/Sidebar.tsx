import { useEffect, useRef, useState } from 'react'
import { Bug, ChevronDown } from 'lucide-react'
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
  xy: '闲鱼',
  boss: 'BOSS直聘',
  x: 'X',
  reddit: 'Reddit',
  appstore: 'App Store',
  cws: 'Chrome 商店',
  g2: 'G2',
}

const MORE_PLATFORMS = new Set(['ks', 'bili', 'wb', 'tieba', 'zhihu'])

export function Sidebar(_props: SidebarProps) {
  const status = useCrawlerStore((state) => state.status)
  const runningCount = useCrawlerStore((state) => state.runningCount)
  const queuedCount = useCrawlerStore((state) => state.queuedCount)
  const runningPlatforms = useCrawlerStore((state) => state.runningPlatforms)
  const config = useCrawlerStore((state) => state.config)
  const selectPlatform = useCrawlerStore((state) => state.selectPlatform)
  const { data: platforms } = usePlatforms()
  const [moreOpen, setMoreOpen] = useState(false)
  const moreRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) {
        setMoreOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  // Poll status
  useCrawlerStatus()

  const activePlatform = config.platform || config.platforms?.[0] || 'xhs'
  const isRunning = status === 'running' || runningCount > 0
  const allPlatforms = platforms || []
  const primaryPlatforms = allPlatforms.filter((p) => !MORE_PLATFORMS.has(p.value))
  const morePlatforms = allPlatforms.filter((p) => MORE_PLATFORMS.has(p.value))
  const activeInMore = MORE_PLATFORMS.has(activePlatform)
  const anyMoreRunning = morePlatforms.some((p) => runningPlatforms.includes(p.value))

  return (
    <header className="h-12 flex-shrink-0 bg-cyber-bg-panel/90 backdrop-blur border-b border-cyber-border-subtle relative z-20">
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

        {/* Center: Primary Platform Tabs + More Dropdown */}
        <nav
          aria-label="采集平台选择"
          className="flex items-center gap-1 py-1"
        >
          {primaryPlatforms.map((p) => {
            const active = activePlatform === p.value
            const platRunning = runningPlatforms.includes(p.value)
            return (
              <button
                key={p.value}
                type="button"
                onClick={() => {
                  selectPlatform(p.value)
                  setMoreOpen(false)
                }}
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
              </button>
            )
          })}

          {morePlatforms.length > 0 && (
            <div className="relative" ref={moreRef}>
              <button
                type="button"
                onClick={() => setMoreOpen((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                  activeInMore
                    ? 'bg-cyber-neon-cyan/15 text-cyber-neon-cyan border border-cyber-neon-cyan/40'
                    : 'text-cyber-text-secondary hover:text-cyber-text-primary hover:bg-cyber-bg-secondary border border-transparent'
                }`}
              >
                {anyMoreRunning && (
                  <span className="w-1.5 h-1.5 rounded-full bg-cyber-neon-green animate-pulse" />
                )}
                <span>
                  {activeInMore
                    ? `更多 (${PLATFORM_LABELS[activePlatform] || activePlatform})`
                    : '更多'}
                </span>
                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${moreOpen ? 'rotate-180' : ''}`} />
              </button>

              {moreOpen && (
                <div className="absolute left-0 top-full mt-1.5 min-w-[132px] py-1 rounded-lg bg-cyber-bg-panel border border-cyber-border-subtle shadow-lg z-30">
                  {morePlatforms.map((p) => {
                    const active = activePlatform === p.value
                    const platRunning = runningPlatforms.includes(p.value)
                    return (
                      <button
                        key={p.value}
                        type="button"
                        onClick={() => {
                          selectPlatform(p.value)
                          setMoreOpen(false)
                        }}
                        className={`w-full px-3 py-1.5 text-left text-xs flex items-center justify-between transition-colors ${
                          active
                            ? 'bg-cyber-neon-cyan/15 text-cyber-neon-cyan font-medium'
                            : 'text-cyber-text-secondary hover:text-cyber-text-primary hover:bg-cyber-bg-secondary'
                        }`}
                      >
                        <span>{PLATFORM_LABELS[p.value] || p.label}</span>
                        {platRunning && (
                          <span className="w-1.5 h-1.5 rounded-full bg-cyber-neon-green animate-pulse" />
                        )}
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          )}
        </nav>

        {/* Right summary */}
        <div className="hidden md:flex items-center justify-end w-[180px] flex-shrink-0 text-[11px] font-mono text-cyber-text-muted">
          当前：{PLATFORM_LABELS[activePlatform] || activePlatform}
          {runningPlatforms.length > 0 ? ` · ${runningPlatforms.length}平台并行` : ''}
        </div>
      </div>
    </header>
  )
}
