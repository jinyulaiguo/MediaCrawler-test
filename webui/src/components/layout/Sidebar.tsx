import { Bug, ShieldAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useCrawlerStore } from '@/store/crawlerStore'
import { useCrawlerStatus, usePlatforms } from '@/hooks/useCrawler'
import { LanguageSwitch } from './LanguageSwitch'
import { ThemeToggle } from './ThemeToggle'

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

export function Sidebar({ onShowDisclaimer }: SidebarProps) {
  const { t } = useTranslation()
  const status = useCrawlerStore((state) => state.status)
  const config = useCrawlerStore((state) => state.config)
  const updateConfig = useCrawlerStore((state) => state.updateConfig)
  const { data: platforms } = usePlatforms()

  // Poll status
  useCrawlerStatus()

  const isRunning = status === 'running'
  const isDisabled = isRunning || status === 'stopping'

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
            {isRunning ? t('status.active') : '待命'}
          </span>
        </div>

        {/* Center: Direct Platform Tabs */}
        <nav
          aria-label="采集平台选择"
          className="flex items-center gap-1 overflow-x-auto no-scrollbar py-1"
        >
          {(platforms || []).map((p) => {
            const active = config.platform === p.value
            return (
              <button
                key={p.value}
                type="button"
                disabled={isDisabled}
                onClick={() => updateConfig({ platform: p.value })}
                className={`px-3 py-1 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-cyber-neon-cyan/15 text-cyber-neon-cyan border border-cyber-neon-cyan/40'
                    : 'text-cyber-text-secondary hover:text-cyber-text-primary hover:bg-cyber-bg-secondary border border-transparent'
                } disabled:opacity-50 disabled:cursor-not-allowed`}
              >
                {PLATFORM_LABELS[p.value] || p.label}
              </button>
            )
          })}
        </nav>

        {/* Right: Quiet Utilities */}
        <div className="flex items-center gap-2 flex-shrink-0">
          <button
            type="button"
            onClick={onShowDisclaimer}
            title="查看合规与免责声明"
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] text-cyber-text-muted hover:text-cyber-text-primary hover:bg-cyber-bg-secondary transition-colors"
          >
            <ShieldAlert className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">合规</span>
          </button>
          <ThemeToggle />
          <LanguageSwitch />
        </div>
      </div>
    </header>
  )
}
