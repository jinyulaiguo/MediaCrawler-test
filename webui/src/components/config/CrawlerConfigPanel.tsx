import type { KeyboardEvent } from 'react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronUp, Play, Settings2, Square, X } from 'lucide-react'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Input } from '@/components/ui/input'
import { Checkbox } from '@/components/ui/checkbox'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { useCrawlerStore } from '@/store/crawlerStore'
import { usePlatforms, useConfigOptions, useStartCrawler, useStopCrawler } from '@/hooks/useCrawler'
import { ParsedIdList } from './ParsedIdList'

type KeywordInputProps = {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

function KeywordInput({ value, onChange, placeholder, disabled }: KeywordInputProps) {
  const [inputValue, setInputValue] = useState('')
  const keywords = value ? value.split(',').map((k) => k.trim()).filter(Boolean) : []

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      const trimmed = inputValue.trim()
      if (trimmed && !keywords.includes(trimmed)) {
        onChange([...keywords, trimmed].join(','))
        setInputValue('')
      }
    }
  }

  const removeKeyword = (keywordToRemove: string) => {
    onChange(keywords.filter((k) => k !== keywordToRemove).join(','))
  }

  return (
    <div className="flex items-center gap-2 flex-wrap min-w-0 flex-1">
      <Input
        value={inputValue}
        onChange={(e) => setInputValue(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={placeholder}
        disabled={disabled}
        className="h-8 text-xs min-w-[160px] flex-1"
      />
      {keywords.map((keyword) => (
        <span
          key={keyword}
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyber-neon-cyan/10 border border-cyber-neon-cyan/30 text-cyber-neon-cyan text-[11px] font-mono"
        >
          {keyword}
          {!disabled && (
            <button
              type="button"
              onClick={() => removeKeyword(keyword)}
              className="hover:text-cyber-neon-pink transition-colors"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      ))}
    </div>
  )
}

export function CrawlerConfigPanel() {
  const { t } = useTranslation('config')
  const [showAdvanced, setShowAdvanced] = useState(false)

  const config = useCrawlerStore((state) => state.config)
  const updateConfig = useCrawlerStore((state) => state.updateConfig)
  const status = useCrawlerStore((state) => state.status)

  const { data: platforms } = usePlatforms()
  const { data: options } = useConfigOptions()
  const { mutate: startCrawler, isPending: isStarting } = useStartCrawler()
  const { mutate: stopCrawler, isPending: isStopping } = useStopCrawler()

  const isDisabled = status === 'running' || status === 'stopping'
  const isRunning = status === 'running'
  const isBusy = isStarting || isStopping || status === 'stopping'

  return (
    <section className="rounded-lg glass-panel float-panel p-3 space-y-2.5 animate-slide-up">
      {/* Row 1: Core Target + Primary Action */}
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="w-[130px] flex-shrink-0">
          <Select
            value={config.platform}
            onValueChange={(value) => updateConfig({ platform: value })}
            disabled={isDisabled}
          >
            <SelectTrigger className="h-8 text-xs">
              <SelectValue placeholder={t('field.platformPlaceholder')} />
            </SelectTrigger>
            <SelectContent>
              {platforms?.map((platform) => (
                <SelectItem key={platform.value} value={platform.value}>
                  {platform.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="w-[125px] flex-shrink-0">
          <Select
            value={config.crawler_type}
            onValueChange={(value) => updateConfig({ crawler_type: value })}
            disabled={isDisabled}
          >
            <SelectTrigger className="h-8 text-xs">
              <SelectValue placeholder={t('field.crawlTypePlaceholder')} />
            </SelectTrigger>
            <SelectContent>
              {options?.crawler_types.map((type) => (
                <SelectItem key={type.value} value={type.value}>
                  {type.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {config.crawler_type === 'search' && (
          <KeywordInput
            placeholder={t('field.keywordsPlaceholder')}
            value={config.keywords}
            onChange={(keywords) => updateConfig({ keywords })}
            disabled={isDisabled}
          />
        )}

        {config.crawler_type === 'detail' && (
          <Input
            value={config.specified_ids}
            onChange={(e) => updateConfig({ specified_ids: e.target.value })}
            disabled={isDisabled}
            placeholder={t(`field.specifiedIdsPlaceholder.${config.platform}`, t('field.specifiedIdsPlaceholder.default'))}
            className="h-8 text-xs font-mono flex-1 min-w-[200px]"
          />
        )}

        {config.crawler_type === 'creator' && (
          <Input
            value={config.creator_ids}
            onChange={(e) => updateConfig({ creator_ids: e.target.value })}
            disabled={isDisabled}
            placeholder={t(`field.creatorIdsPlaceholder.${config.platform}`, t('field.creatorIdsPlaceholder.default'))}
            className="h-8 text-xs font-mono flex-1 min-w-[200px]"
          />
        )}

        <div className="ml-auto flex-shrink-0">
          {isRunning ? (
            <Button
              onClick={() => stopCrawler()}
              disabled={isBusy}
              className="h-8 px-4 bg-cyber-neon-pink text-white font-mono font-bold text-xs tracking-wider hover:bg-cyber-neon-pink/90 hover:shadow-glow-pink-sm"
            >
              <Square className="w-3.5 h-3.5" />
              {isStopping ? t('button.stopping') : t('button.terminate')}
            </Button>
          ) : (
            <Button
              onClick={() => startCrawler(config)}
              disabled={isBusy}
              className="h-8 px-4 bg-cyber-neon-cyan text-cyber-bg-primary font-mono font-bold text-xs tracking-wider hover:bg-cyber-neon-cyan/90 hover:shadow-glow-cyan-sm"
            >
              <Play className="w-3.5 h-3.5" />
              {isStarting ? t('button.initiating') : t('button.initiateScan')}
            </Button>
          )}
        </div>
      </div>

      {/* Row 2: Compact Auth / Format / Toggles + Advanced Trigger */}
      <div className="flex flex-wrap items-center gap-3 pt-1 border-t border-cyber-border-subtle/40 text-xs font-mono">
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] text-cyber-text-muted">{t('field.saveFormat')}:</span>
          <Select
            value={config.save_option}
            onValueChange={(value) => updateConfig({ save_option: value })}
            disabled={isDisabled}
          >
            <SelectTrigger className="h-7 w-[115px] text-[11px]">
              <SelectValue placeholder={t('field.saveFormatPlaceholder')} />
            </SelectTrigger>
            <SelectContent>
              {options?.save_options.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="flex items-center gap-1.5">
          <span className="text-[11px] text-cyber-text-muted">{t('field.loginMethod')}:</span>
          <Select
            value={config.login_type}
            onValueChange={(value) => updateConfig({ login_type: value })}
            disabled={isDisabled}
          >
            <SelectTrigger className="h-7 w-[115px] text-[11px]">
              <SelectValue placeholder={t('field.loginMethodPlaceholder')} />
            </SelectTrigger>
            <SelectContent>
              {options?.login_types.map((type) => (
                <SelectItem key={type.value} value={type.value}>
                  {type.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <label className="flex items-center gap-1.5 cursor-pointer text-[11px] text-cyber-text-primary">
          <Checkbox
            checked={config.enable_comments}
            onCheckedChange={(checked) => {
              const isChecked = checked === true
              updateConfig({
                enable_comments: isChecked,
                enable_sub_comments: isChecked ? config.enable_sub_comments : false,
              })
            }}
            disabled={isDisabled}
          />
          {t('field.commentExtraction')}
        </label>

        <label className="flex items-center gap-1.5 cursor-pointer text-[11px] text-cyber-text-primary">
          <Checkbox
            checked={config.enable_sub_comments}
            onCheckedChange={(checked) => updateConfig({ enable_sub_comments: checked === true })}
            disabled={isDisabled || !config.enable_comments}
          />
          {t('field.subComments')}
        </label>

        <label className="flex items-center gap-1.5 cursor-pointer text-[11px] text-cyber-text-primary">
          <Checkbox
            checked={config.enable_media}
            onCheckedChange={(checked) => updateConfig({ enable_media: checked === true })}
            disabled={isDisabled}
          />
          {t('field.downloadMedia')}
        </label>

        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setShowAdvanced((v) => !v)}
          className="ml-auto h-7 px-2 text-[11px] text-cyber-text-secondary hover:text-cyber-neon-cyan"
        >
          <Settings2 className="w-3.5 h-3.5 mr-1" />
          高级选项
          {showAdvanced ? <ChevronUp className="w-3.5 h-3.5 ml-1" /> : <ChevronDown className="w-3.5 h-3.5 ml-1" />}
        </Button>
      </div>

      {/* Collapsible Advanced Options */}
      {showAdvanced && (
        <div className="pt-2 border-t border-cyber-border-subtle/40 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="space-y-1">
            <Label className="text-[11px] text-cyber-text-secondary font-mono">{t('field.startPage')}</Label>
            <Input
              type="number"
              min={1}
              value={config.start_page}
              onChange={(e) => updateConfig({ start_page: parseInt(e.target.value) || 1 })}
              disabled={isDisabled}
              className="h-8 text-xs"
            />
          </div>

          <div className="flex items-center gap-2 pt-5">
            <Checkbox
              checked={config.headless}
              onCheckedChange={(checked) => updateConfig({ headless: checked === true })}
              disabled={isDisabled}
            />
            <span className="text-xs font-mono text-cyber-text-primary">{t('field.headlessMode')}</span>
          </div>

          {config.login_type === 'cookie' && (
            <div className="space-y-1 md:col-span-3">
              <Label className="text-[11px] text-cyber-text-secondary font-mono">{t('field.cookies')}</Label>
              <Input
                value={config.cookies}
                onChange={(e) => updateConfig({ cookies: e.target.value })}
                disabled={isDisabled}
                placeholder={t('field.cookiesPlaceholder')}
                className="h-8 text-xs font-mono"
              />
            </div>
          )}

          {config.crawler_type === 'detail' && (
            <div className="md:col-span-3">
              <ParsedIdList
                value={config.specified_ids}
                platform={config.platform}
                type="detail"
                disabled={isDisabled}
              />
            </div>
          )}

          {config.crawler_type === 'creator' && (
            <div className="md:col-span-3">
              <ParsedIdList
                value={config.creator_ids}
                platform={config.platform}
                type="creator"
                disabled={isDisabled}
              />
            </div>
          )}
        </div>
      )}
    </section>
  )
}
