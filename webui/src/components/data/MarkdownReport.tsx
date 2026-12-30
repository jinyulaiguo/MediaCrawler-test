import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface MarkdownReportProps {
  content: string
  className?: string
}

export function MarkdownReport({ content, className = '' }: MarkdownReportProps) {
  return (
    <div className={`text-xs leading-relaxed text-cyber-text-primary print:text-slate-900 ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="text-base font-bold text-cyber-neon-cyan print:text-slate-900 mt-4 mb-2 pb-1 border-b border-cyber-border-subtle print:border-slate-300">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-sm font-bold text-cyber-neon-cyan print:text-slate-900 mt-4 mb-2">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-xs font-bold text-emerald-400 print:text-slate-800 mt-3 mb-1.5">
              {children}
            </h3>
          ),
          p: ({ children }) => <p className="my-1.5 leading-relaxed">{children}</p>,
          ul: ({ children }) => <ul className="list-disc pl-5 my-1.5 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal pl-5 my-1.5 space-y-1">{children}</ol>,
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="my-2 pl-3 border-l-2 border-cyber-neon-cyan/60 print:border-slate-400 text-cyber-text-secondary print:text-slate-700 bg-cyber-bg-secondary/40 print:bg-slate-50 py-1 pr-2 rounded-r">
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div className="my-2.5 overflow-x-auto rounded border border-cyber-border-subtle print:border-slate-300">
              <table className="w-full text-left border-collapse text-xs">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-cyber-bg-secondary/80 print:bg-slate-100 text-cyber-text-muted print:text-slate-800 font-semibold">
              {children}
            </thead>
          ),
          tr: ({ children }) => (
            <tr className="border-b border-cyber-border-subtle/50 print:border-slate-200 break-inside-avoid">
              {children}
            </tr>
          ),
          th: ({ children }) => (
            <th className="px-2.5 py-1.5 border-r last:border-r-0 border-cyber-border-subtle/40 print:border-slate-200">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-2.5 py-1.5 border-r last:border-r-0 border-cyber-border-subtle/40 print:border-slate-200 align-top">
              {children}
            </td>
          ),
          code: ({ children }) => (
            <code className="px-1 py-0.5 rounded bg-cyber-bg-secondary print:bg-slate-100 text-cyber-neon-cyan print:text-slate-800 font-mono text-[11px]">
              {children}
            </code>
          ),
          strong: ({ children }) => (
            <strong className="font-semibold text-amber-300 print:text-slate-900">{children}</strong>
          ),
          hr: () => <hr className="my-3 border-cyber-border-subtle print:border-slate-300" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}
