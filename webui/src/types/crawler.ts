export interface CrawlerConfig {
  platform: string
  platforms: string[]
  engine: 'native' | 'ego_lite'
  login_type: string
  crawler_type: string
  keywords: string
  specified_ids: string  // 详情模式下的帖子/视频ID
  creator_ids: string    // 创作者模式下的创作者ID
  start_page: number
  enable_comments: boolean
  enable_sub_comments: boolean
  enable_media: boolean  // 是否下载媒体（封面/视频/图文图片），支持 xhs/dy/ks/bili/wb
  save_option: string
  cookies: string
  headless: boolean
  max_notes_count?: number
  min_delay_sec?: number
  max_delay_sec?: number
  xhs_sort_type?: string
  xhs_note_type?: string
  xhs_publish_time?: string
  xhs_search_scope?: string
  xhs_location?: string
  dy_sort_type?: string
  dy_publish_time?: string
  dy_duration?: string
  dy_search_scope?: string
  dy_content_type?: string
  xy_sort_type?: string
  xy_price_min?: string
  xy_price_max?: string
  xy_quick_tags?: string
  boss_city?: string
  boss_job_type?: string
  boss_salary?: string
  boss_experience?: string
  boss_degree?: string
  boss_scale?: string
  boss_stage?: string
  x_sort_tab?: string
  x_lang?: string
  x_min_faves?: number
  x_min_retweets?: number
  x_since?: string
  x_until?: string
  reddit_sort?: string
  reddit_time_range?: string
  reddit_subreddit?: string
  appstore_country?: string
  appstore_rating?: string
  appstore_sort?: string
  appstore_min_len?: number
  cws_lang?: string
  cws_rating?: string
  cws_sort?: string
  cws_min_len?: number
  g2_rating?: string
  g2_sort?: string
  g2_min_len?: number
}

export interface CrawlerStatus {
  status: 'idle' | 'running' | 'stopping' | 'error'
  platform: string | null
  crawler_type: string | null
  started_at: string | null
  error_message: string | null
  running_count?: number
  queued_count?: number
  running_platforms?: string[]
}

export type TaskStatus = 'queued' | 'running' | 'stopping' | 'completed' | 'stopped' | 'failed'

export interface CrawlerTask {
  id: string
  platform: string
  engine: 'native' | 'ego_lite'
  crawler_type: string
  keywords: string
  status: TaskStatus
  created_at: string
  started_at: string | null
  finished_at: string | null
  error_message: string | null
  config: Partial<CrawlerConfig>
}

export interface LogEntry {
  id: number
  timestamp: string
  level: 'info' | 'warning' | 'error' | 'success' | 'debug'
  message: string
  task_id?: string | null
  platform?: string | null
}

export interface DataFile {
  name: string
  path: string
  platform?: string
  size: number
  modified_at: number
  record_count: number | null
  type: string
}

export interface Platform {
  value: string
  label: string
  icon: string
}

export interface ConfigOption {
  value: string
  label: string
}
