import { useState } from 'react'
import { Database, ListTodo, Terminal as TerminalIcon } from 'lucide-react'
import { Terminal } from '@/components/console/Terminal'
import { DataExplorer } from '@/components/data/DataExplorer'
import { TaskQueuePanel } from '@/components/tasks/TaskQueuePanel'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useLogWebSocket } from '@/hooks/useWebSocket'
import { useCrawlerStore } from '@/store/crawlerStore'

export function MainContent() {
  const [activeTab, setActiveTab] = useState('console')
  const runningCount = useCrawlerStore((state) => state.runningCount)
  const queuedCount = useCrawlerStore((state) => state.queuedCount)

  // Connect to WebSocket for logs
  useLogWebSocket()

  const activeBadge = runningCount + queuedCount

  return (
    <main className="flex-1 flex flex-col overflow-hidden min-h-0 relative z-10">
      <Tabs value={activeTab} onValueChange={setActiveTab} className="flex-1 flex flex-col overflow-hidden min-h-0">
        <div className="flex items-center justify-between mb-2 flex-shrink-0">
          <TabsList className="h-8">
            <TabsTrigger value="console" className="text-xs font-mono h-7 px-3 gap-1.5">
              <TerminalIcon className="w-3.5 h-3.5" />
              系统控制台
            </TabsTrigger>
            <TabsTrigger value="tasks" className="text-xs font-mono h-7 px-3 gap-1.5">
              <ListTodo className="w-3.5 h-3.5" />
              任务队列
              {activeBadge > 0 && (
                <span className="ml-0.5 px-1.5 py-0 rounded-full bg-cyber-neon-cyan/20 text-cyber-neon-cyan text-[10px]">
                  {activeBadge}
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="data" className="text-xs font-mono h-7 px-3 gap-1.5">
              <Database className="w-3.5 h-3.5" />
              数据文件与预览
            </TabsTrigger>
          </TabsList>
        </div>

        <TabsContent value="console" className="flex-1 overflow-hidden min-h-0 mt-0">
          <Terminal />
        </TabsContent>

        <TabsContent value="tasks" className="flex-1 overflow-auto min-h-0 mt-0 rounded-lg glass-panel p-4">
          <TaskQueuePanel onViewLogs={() => setActiveTab('console')} />
        </TabsContent>

        <TabsContent value="data" className="flex-1 overflow-auto min-h-0 mt-0 rounded-lg glass-panel p-4">
          <DataExplorer />
        </TabsContent>
      </Tabs>
    </main>
  )
}
