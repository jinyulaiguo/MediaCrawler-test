import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { ChevronLeft, ChevronRight, Download } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { dataApi } from '@/lib/api'
import { DataPreviewTable } from './DataPreviewTable'
import type { DataFile } from '@/types/crawler'

interface DataPreviewDialogProps {
  file: DataFile
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function DataPreviewDialog({ file, open, onOpenChange }: DataPreviewDialogProps) {
  const { t } = useTranslation('data')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)

  useEffect(() => {
    if (open) {
      setPage(1)
    }
  }, [open, file.path])

  const offset = (page - 1) * pageSize

  const { data, isLoading, error } = useQuery({
    queryKey: ['filePreview', file.path, page, pageSize],
    queryFn: async () => {
      const { data } = await dataApi.getFileContent(file.path, pageSize, offset)
      return data
    },
    enabled: open,
  })

  const total = data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  const handleDownload = () => {
    const url = dataApi.getDownloadUrl(file.path)
    window.open(url, '_blank')
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-6xl w-[95vw] h-[85vh] max-h-[85vh] flex flex-col overflow-hidden">
        <DialogHeader className="flex-shrink-0">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <DialogTitle className="font-mono text-cyber-neon-cyan">
                {file.name}
              </DialogTitle>
              <Badge variant="outline" className="font-mono text-[10px]">
                .{file.type.toUpperCase()}
              </Badge>
              {data && (
                <Badge variant="default" className="font-mono text-[10px]">
                  {t('preview.records', { count: data.total })}
                </Badge>
              )}
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={handleDownload}
              className="font-mono text-xs"
            >
              <Download className="w-3 h-3 mr-1" />
              {t('preview.download')}
            </Button>
          </div>
        </DialogHeader>

        {/* 内容区域 */}
        <div className="flex-1 overflow-hidden min-h-0 mt-4">
          {isLoading ? (
            <div className="flex items-center justify-center h-full">
              <div className="text-cyber-text-muted font-mono animate-pulse">
                {t('preview.loading')}
              </div>
            </div>
          ) : error ? (
            <div className="flex items-center justify-center h-full">
              <div className="text-cyber-neon-pink font-mono">
                {t('preview.error')}
              </div>
            </div>
          ) : data ? (
            <DataPreviewTable
              data={data.data}
              columns={data.columns}
            />
          ) : null}
        </div>

        {/* 分页控制栏 */}
        {data && total > 0 && (
          <div className="flex items-center justify-between pt-3 border-t border-cyber-border-subtle flex-shrink-0 text-xs font-mono">
            <div className="flex items-center gap-2 text-cyber-text-muted">
              <span>共 {total} 条</span>
              <span>·</span>
              <span>第 {page} / {totalPages} 页</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value))
                  setPage(1)
                }}
                className="ml-2 h-7 rounded border border-cyber-border-subtle bg-cyber-bg-secondary px-2 text-xs text-cyber-text-primary"
              >
                <option value={20}>20 条/页</option>
                <option value={50}>50 条/页</option>
                <option value={100}>100 条/页</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1 || isLoading}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="h-7 px-2.5 text-xs"
              >
                <ChevronLeft className="w-3.5 h-3.5 mr-1" />
                上一页
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= totalPages || isLoading}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="h-7 px-2.5 text-xs"
              >
                下一页
                <ChevronRight className="w-3.5 h-3.5 ml-1" />
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
