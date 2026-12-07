import type { ReactNode } from 'react'
import { TONE_CLASSES, eventMeta, type Tone } from '../../lib/eventStyles'
import { PRIORITY_META, RECOMMENDATION_STATUS_META, TASK_STATUS_META } from '../../lib/workflowStyles'

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset whitespace-nowrap ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  )
}

export function EventTypeBadge({ type }: { type: string }) {
  const meta = eventMeta(type)
  return <Badge tone={meta.tone}>{meta.label}</Badge>
}

export function StatusBadge({ status }: { status: string }) {
  const tone: Tone = status === 'active' || status === 'open' ? 'green' : 'neutral'
  return <Badge tone={tone}>{status.charAt(0).toUpperCase() + status.slice(1)}</Badge>
}

export function PriorityBadge({ priority }: { priority: string }) {
  const meta = PRIORITY_META[priority] ?? { label: priority, tone: 'neutral' as Tone }
  return <Badge tone={meta.tone}>{meta.label} priority</Badge>
}

export function RecommendationStatusBadge({ status }: { status: string }) {
  const meta = RECOMMENDATION_STATUS_META[status] ?? { label: status, tone: 'neutral' as Tone }
  return <Badge tone={meta.tone}>{meta.label}</Badge>
}

export function TaskStatusBadge({ status }: { status: string }) {
  const meta = TASK_STATUS_META[status] ?? { label: status, tone: 'neutral' as Tone }
  return <Badge tone={meta.tone}>{meta.label}</Badge>
}
