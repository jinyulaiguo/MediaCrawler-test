import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { crawlerApi, configApi } from '@/lib/api'
import { useCrawlerStore } from '@/store/crawlerStore'
import type { CrawlerConfig } from '@/types/crawler'

export function useCrawlerStatus() {
  const setStatus = useCrawlerStore((state) => state.setStatus)
  const setRunningInfo = useCrawlerStore((state) => state.setRunningInfo)

  return useQuery({
    queryKey: ['crawlerStatus'],
    queryFn: async () => {
      const { data } = await crawlerApi.getStatus()
      setStatus(data.status)
      setRunningInfo(
        data.platform,
        data.crawler_type,
        data.started_at,
        data.running_count ?? 0,
        data.queued_count ?? 0,
        data.running_platforms ?? []
      )
      return data
    },
    refetchInterval: 2000,
  })
}

export function useCrawlerTasks() {
  return useQuery({
    queryKey: ['crawlerTasks'],
    queryFn: async () => {
      const { data } = await crawlerApi.getTasks(100)
      return data.tasks
    },
    refetchInterval: 2000,
  })
}

export function useStartCrawler() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (config: CrawlerConfig) => crawlerApi.start(config),
    onSuccess: (res) => {
      const count = res.data?.tasks?.length ?? 1
      toast.success(`已提交 ${count} 个平台任务`)
      queryClient.invalidateQueries({ queryKey: ['crawlerStatus'] })
      queryClient.invalidateQueries({ queryKey: ['crawlerTasks'] })
    },
    onError: (error: Error) => {
      toast.error(`提交任务失败: ${error.message}`)
    },
  })
}

export function useStopCrawler() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (taskId?: string) => crawlerApi.stop(taskId),
    onSuccess: () => {
      toast.success('已停止任务')
      queryClient.invalidateQueries({ queryKey: ['crawlerStatus'] })
      queryClient.invalidateQueries({ queryKey: ['crawlerTasks'] })
    },
    onError: (error: Error) => {
      toast.error(`停止失败: ${error.message}`)
    },
  })
}

export function useStartExistingTask() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (taskId: string) => crawlerApi.startTask(taskId),
    onSuccess: () => {
      toast.success('任务已手动加入队列')
      queryClient.invalidateQueries({ queryKey: ['crawlerStatus'] })
      queryClient.invalidateQueries({ queryKey: ['crawlerTasks'] })
    },
    onError: (error: Error) => {
      toast.error(`启动失败: ${error.message}`)
    },
  })
}

export function useDeleteTask() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (taskId: string) => crawlerApi.deleteTask(taskId),
    onSuccess: () => {
      toast.success('已删除任务记录')
      queryClient.invalidateQueries({ queryKey: ['crawlerTasks'] })
    },
    onError: (error: Error) => {
      toast.error(`删除失败: ${error.message}`)
    },
  })
}

export function useCrawlerLogs() {
  const setLogs = useCrawlerStore((state) => state.setLogs)

  return useQuery({
    queryKey: ['crawlerLogs'],
    queryFn: async () => {
      const { data } = await crawlerApi.getLogs(500)
      setLogs(data.logs)
      return data.logs
    },
    refetchInterval: false, // Use WebSocket instead
  })
}

export function usePlatforms() {
  return useQuery({
    queryKey: ['platforms'],
    queryFn: async () => {
      const { data } = await configApi.getPlatforms()
      return data.platforms
    },
    staleTime: Infinity,
  })
}

export function useConfigOptions() {
  return useQuery({
    queryKey: ['configOptions'],
    queryFn: async () => {
      const { data } = await configApi.getOptions()
      return data
    },
    staleTime: Infinity,
  })
}
