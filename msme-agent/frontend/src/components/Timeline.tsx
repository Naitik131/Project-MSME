import { Link } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import { ArrowDownLeft, ArrowUpRight, Brain, FileText, MessagesSquare, Zap } from 'lucide-react'
import type { TimelineItem } from '../api/types'
import { formatDateTime, stripMarkdown } from '../lib/format'
import { Badge, EventTypeBadge } from './ui/Badge'

function iconFor(item: TimelineItem): LucideIcon {
  switch (item.item_type) {
    case 'conversation_started':
      return MessagesSquare
    case 'business_event':
      return Zap
    case 'memory':
      return Brain
    case 'conversation_summary':
      return FileText
    case 'message':
      return item.metadata.direction === 'outbound' ? ArrowUpRight : ArrowDownLeft
    default:
      return FileText
  }
}

function Tag({ item }: { item: TimelineItem }) {
  if (item.item_type === 'business_event' && typeof item.metadata.event_type === 'string') {
    return <EventTypeBadge type={item.metadata.event_type} />
  }
  if (item.item_type === 'memory') {
    const superseded = item.metadata.status === 'superseded'
    return <Badge tone={superseded ? 'neutral' : 'violet'}>{superseded ? 'Superseded memory' : 'Memory'}</Badge>
  }
  return null
}

export function Timeline({ items }: { items: TimelineItem[] }) {
  // Newest first reads better on a dashboard; backend returns oldest first.
  const ordered = [...items].reverse()

  return (
    <ol className="relative px-5 py-4">
      {ordered.map((item, index) => {
        const Icon = iconFor(item)
        const key = `${item.item_type}-${item.event_id ?? item.memory_id ?? item.message_id ?? item.conversation_id}-${index}`
        const muted = item.item_type === 'memory' && item.metadata.status === 'superseded'
        return (
          <li key={key} className="relative flex gap-3 pb-5 last:pb-0">
            {index < ordered.length - 1 && (
              <span className="absolute top-7 bottom-0 left-[13px] w-px bg-zinc-200" aria-hidden="true" />
            )}
            <span className="relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-zinc-200 bg-white">
              <Icon className="h-3.5 w-3.5 text-zinc-500" strokeWidth={1.75} />
            </span>
            <div className={`min-w-0 flex-1 pt-0.5 ${muted ? 'opacity-60' : ''}`}>
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-medium text-zinc-900">{item.title}</p>
                <Tag item={item} />
              </div>
              {item.description && item.item_type !== 'business_event' && (
                <p className="mt-0.5 text-sm leading-relaxed whitespace-pre-line text-zinc-600 line-clamp-3">
                  {stripMarkdown(item.description)}
                </p>
              )}
              <div className="mt-1 flex flex-wrap gap-x-3 text-[11px] text-zinc-400">
                <time>{formatDateTime(item.timestamp)}</time>
                {item.conversation_id != null && (
                  <Link
                    to={`/conversations/${item.conversation_id}${item.message_id ? `#message-${item.message_id}` : ''}`}
                    className="hover:text-zinc-700"
                  >
                    Conversation #{item.conversation_id}
                    {item.message_id ? ` · message #${item.message_id}` : ''}
                  </Link>
                )}
              </div>
            </div>
          </li>
        )
      })}
    </ol>
  )
}
