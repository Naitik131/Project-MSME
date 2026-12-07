import { Link } from 'react-router-dom'
import { Quote } from 'lucide-react'
import type { BusinessEvent } from '../api/types'
import { eventDetailItems, formatDateTime } from '../lib/format'
import { EventTypeBadge } from './ui/Badge'

export function EventList({
  events,
  customerNames,
  showConversationLink = true,
  compact = false,
}: {
  events: BusinessEvent[]
  customerNames?: Map<number, string>
  showConversationLink?: boolean
  compact?: boolean
}) {
  return (
    <ul className="divide-y divide-zinc-100">
      {events.map((event) => {
        const details = eventDetailItems(event.details)
        const customerName = customerNames?.get(event.customer_id)
        return (
          <li key={event.id} className="px-5 py-3.5">
            <div className="flex flex-wrap items-center gap-2">
              <EventTypeBadge type={event.event_type} />
              <span className="text-sm font-medium text-zinc-900">{event.title}</span>
            </div>

            {!compact && details.length > 0 && (
              <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs">
                {details.map((d) => (
                  <div key={d.label} className="flex gap-1.5">
                    <dt className="text-zinc-400">{d.label}</dt>
                    <dd className="text-zinc-700">{d.value}</dd>
                  </div>
                ))}
              </dl>
            )}

            {!compact && event.details.evidence && (
              <p className="mt-2 flex gap-1.5 text-xs text-zinc-500 italic">
                <Quote className="mt-0.5 h-3 w-3 shrink-0 text-zinc-300" />
                {event.details.evidence}
              </p>
            )}

            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-zinc-400">
              <span>{formatDateTime(event.created_at)}</span>
              {customerName && (
                <Link to={`/customers/${event.customer_id}`} className="hover:text-zinc-700">
                  {customerName}
                </Link>
              )}
              {showConversationLink && (
                <Link to={`/conversations/${event.conversation_id}#message-${event.source_message_id}`} className="hover:text-zinc-700">
                  Conversation #{event.conversation_id} · message #{event.source_message_id}
                </Link>
              )}
              <span title="Extraction confidence">{Math.round(event.confidence * 100)}% confidence</span>
            </div>
          </li>
        )
      })}
    </ul>
  )
}
