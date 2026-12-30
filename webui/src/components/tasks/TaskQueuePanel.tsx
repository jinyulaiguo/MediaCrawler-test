import { Play, Square, Trash2, Terminal as TerminalIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useCrawlerTasks, useDeleteTask, useStartExistingTask, useStopCrawler } from '@/hooks/useCrawler'
import { useCrawlerStore } from '@/store/crawlerStore'
import type { TaskStatus } from '@/types/crawler'

interface TaskQueuePanelProps {
  onViewLogs: () => void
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

const STATUS_BADGE: Record<TaskStatus, { label: string; cls: string }> = {
  queued: { label: '排队中', cls: 'border-amber-500/40 bg-amber-500/10 text-amber-400' },
  running: { label: '运行中', cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-400' },
  stopping: { label: '停止中', cls: 'border-orange-500/40 bg-orange-500/10 text-orange-400' },
  completed: { label: '已完成', cls: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-400' },
  stopped: { label: '已停止', cls: 'border-slate-500/40 bg-slate-500/10 text-slate-400' },
  failed: { label: '失败', cls: 'border-rose-500/40 bg-rose-500/10 text-rose-400' },
}

export function TaskQueuePanel({ onViewLogs }: TaskQueuePanelProps) {
  const { data: tasks = [], isLoading } = useCrawlerTasks()
  const { mutate: stopTask } = useStopCrawler()
  const { mutate: startExistingTask } = useStartExistingTask()
  const { mutate: deleteTask } = useDeleteTask()
  const setSelectedTaskId = useCrawlerStore((state) => state.setSelectedTaskId)

  const handleOpenLogs = (taskId: string) => {
    setSelectedTaskId(taskId)
    onViewLogs()
  }

  if (isLoading) {
    return <div className="text-xs text-cyber-text-muted py-8 text-center">加载任务列表中...</div>
  }

  if (!tasks.length) {
    return (
      <div className="text-xs text-cyber-text-muted py-12 text-center font-mono">
        暂无任务记录。请在上方选择平台并点击「提交任务」。
      </div>
    )
  }

  return (
    <div className="space-y-2">
      {tasks.map((task) => {
        const badge = STATUS_BADGE[task.status] || STATUS_BADGE.stopped
        const isActive = task.status === 'running' || task.status === 'queued' || task.status === 'stopping'
        return (
          <div
            key={task.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-cyber-border-subtle bg-cyber-bg-secondary/60 px-3.5 py-2.5 text-xs"
          >
            <div className="flex flex-wrap items-center gap-2.5 min-w-0">
              <span className={`px-2 py-0.5 rounded-full border font-mono text-[11px] ${badge.cls}`}>
                {badge.label}
              </span>
              <span className="font-semibold text-cyber-text-primary">
                {PLATFORM_LABELS[task.platform] || task.platform}
              </span>
              <span className="px-1.5 py-0.5 rounded bg-cyber-bg-panel border border-cyber-border-subtle font-mono text-[10px] text-cyber-text-secondary">
                {task.engine === 'ego_lite' ? 'ego-lite' : '原生'}
              </span>
              <span className="font-mono text-cyber-text-primary truncate max-w-[260px]">
                {task.keywords || task.crawler_type}
              </span>
              <span className="font-mono text-[11px] text-cyber-text-muted">#{task.id}</span>
              {task.error_message && (
                <span className="text-[11px] text-rose-400 truncate max-w-[320px]" title={task.error_message}>
                  {task.error_message}
                </span>
              )}
            </div>

            <div className="flex items-center gap-1.5 flex-shrink-0">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => handleOpenLogs(task.id)}
                className="h-7 px-2 text-[11px] text-cyber-text-secondary hover:text-cyber-neon-cyan"
              >
                <TerminalIcon className="w-3.5 h-3.5 mr-1" />
                日志
              </Button>

              {isActive ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => stopTask(task.id)}
                  className="h-7 px-2 text-[11px] text-rose-400 hover:bg-rose-500/10"
                >
                  <Square className="w-3 h-3 mr-1" />
                  停止
                </Button>
              ) : (
                <>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => startExistingTask(task.id)}
                    className="h-7 px-2 text-[11px] text-cyan-400 hover:bg-cyan-500/10"
                  >
                    <Play className="w-3 h-3 mr-1" />
                    启动
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => deleteTask(task.id)}
                    className="h-7 px-2 text-[11px] text-cyber-text-muted hover:text-rose-400"
                  >
                    <Trash2 className="w-3 h-3" />
                  </Button>
                </>
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}
