import axios from 'axios'

import type {
  CrawlerConfig,
  CrawlerStatus,
  CrawlerTask,
  LogEntry,
  DataFile,
  Platform,
  ConfigOption,
} from '@/types/crawler'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

export type {
  CrawlerConfig,
  CrawlerStatus,
  CrawlerTask,
  LogEntry,
  DataFile,
  Platform,
  ConfigOption,
}

export interface FilePreviewResponse {
  data: Record<string, unknown>[]
  total: number
  offset?: number
  limit?: number
  columns?: string[]
}

// API functions
export const crawlerApi = {
  start: (config: CrawlerConfig) =>
    api.post<{ status: string; message: string; tasks: CrawlerTask[] }>('/crawler/start', config),
  stop: (taskId?: string) =>
    api.post('/crawler/stop', null, { params: taskId ? { task_id: taskId } : undefined }),
  getStatus: () => api.get<CrawlerStatus>('/crawler/status'),
  getLogs: (limit = 100, taskId?: string) =>
    api.get<{ logs: LogEntry[] }>('/crawler/logs', { params: { limit, task_id: taskId } }),
  getTasks: (limit = 100) =>
    api.get<{ tasks: CrawlerTask[] }>('/crawler/tasks', { params: { limit } }),
  startTask: (taskId: string) =>
    api.post<{ status: string; task: CrawlerTask }>(`/crawler/tasks/${taskId}/start`),
  deleteTask: (taskId: string) => api.delete(`/crawler/tasks/${taskId}`),
}

export interface BossInsightsResponse {
  summary: {
    raw_total: number
    dedup_total: number
    duplicate_removed: number
    headhunter_count: number
    inactive_count: number
    daily_or_hourly_count: number
    invalid_salary_count: number
    analyzed_count: number
    valid_salary_count: number
    median_monthly_k: number | null
    p25_monthly_k: number | null
    p75_monthly_k: number | null
    median_annual_w: number | null
  }
  city_exp_matrix: {
    city: string
    experience: string
    job_count: number
    p25_monthly_k: number
    median_monthly_k: number
    p75_monthly_k: number
    median_annual_w: number
  }[]
  scale_stats: {
    brand_scale: string
    job_count: number
    median_monthly_k: number
  }[]
  skill_quadrant: {
    skill: string
    job_count: number
    rate_pct: number
    median_monthly_k: number | null
    premium_pct: number | null
    quadrant: string
  }[]
}

export const dataApi = {
  getFiles: (platform?: string, fileType?: string) =>
    api.get<{ files: DataFile[] }>('/data/files', { params: { platform, file_type: fileType } }),
  getFileContent: (path: string, limit = 50, offset = 0) =>
    api.get<FilePreviewResponse>('/data/files/' + path, { params: { preview: true, limit, offset } }),
  getStats: () => api.get('/data/stats'),
  getDownloadUrl: (path: string) => `/api/data/download/${path}`,
  getBossInsights: (params?: {
    exclude_headhunter?: boolean
    active_only?: boolean
    min_samples?: number
  }) => api.get<BossInsightsResponse>('/data/boss/insights', { params }),
}

export const configApi = {
  getPlatforms: () => api.get<{ platforms: Platform[] }>('/config/platforms'),
  getOptions: () =>
    api.get<{
      login_types: ConfigOption[]
      crawler_types: ConfigOption[]
      save_options: ConfigOption[]
    }>('/config/options'),
}

export interface EnvCheckResult {
  success: boolean
  message: string
  output?: string
  error?: string
}

export const envApi = {
  check: () => api.get<EnvCheckResult>('/env/check'),
}

export default api
