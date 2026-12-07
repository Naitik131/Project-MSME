import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Loader2, X } from 'lucide-react'
import type { ComponentResult, ProcessingResult } from '../api/types'
import { humanize } from '../lib/format'
import type { Tone } from '../lib/eventStyles'
import { Badge } from './ui/Badge'

const COMPONENT_LABELS: Record<string, string> = {
  summary: 'Conversation summary',
  memory: 'Customer memory',
  events: 'Business events',
}

const STATUS_TONE: Record<string, Tone> = {
  processed: 'green',
  up_to_date: 'neutral',
  skipped_trivial: 'neutral',
  skipped_no_customer: 'amber',
  failed: 'red',
}

function componentDetail(name: string, r: ComponentResult): string {
  if (r.status === 'failed') return `Failed (${r.error ?? 'error'}). Will retry these messages next time.`
  if (r.status === 'up_to_date') return 'No new messages.'
  if (r.status === 'skipped_no_customer') return 'Skipped: conversation has no linked customer.'
  if (r.status === 'skipped_trivial') return `${r.messages_processed} small-talk message(s); no AI call needed.`
  const parts = [`${r.messages_processed} message(s) processed`]
  if (name === 'events' && r.events_created != null) parts.push(`${r.events_created} new event(s)`)
  if (name === 'memory' && r.memory_actions) {
    const { add = 0, update = 0 } = r.memory_actions
    parts.push(`${add} added, ${update} updated`)
  }
  if (r.has_more) parts.push('more messages remain. Run again to continue')
  return parts.join(' · ')
}

export function ProcessingResultPanel({
  pending,
  result,
  error,
  onDismiss,
}: {
  pending: boolean
  result?: ProcessingResult
  error?: string
  onDismiss: () => void
}) {
  if (pending) {
    return (
      <div className="flex items-center gap-2.5 rounded-lg border border-zinc-200 bg-white px-4 py-3 text-sm text-zinc-600">
        <Loader2 className="h-4 w-4 animate-spin text-zinc-400" />
        Processing new messages: updating summary, customer memory and business events…
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex items-start gap-2.5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <p className="flex-1">{error}</p>
        <DismissButton onClick={onDismiss} />
      </div>
    )
  }

  if (!result) return null

  const ok = result.status === 'completed' || result.status === 'up_to_date'
  const heading: Record<string, string> = {
    completed: 'Processing complete',
    up_to_date: 'Already up to date: no new messages to process',
    partial: 'Processing partly completed',
    failed: 'Processing failed. Messages are kept and will be retried.',
  }

  return (
    <div className={`rounded-lg border bg-white ${ok ? 'border-zinc-200' : 'border-amber-200'}`}>
      <div className="flex items-start gap-2.5 border-b border-zinc-100 px-4 py-3">
        {ok ? (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
        ) : (
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        )}
        <div className="flex-1 text-sm">
          <p className="font-medium text-zinc-900">{heading[result.status] ?? humanize(result.status)}</p>
          {result.recommendations_created != null && result.recommendations_created > 0 && (
            <p className="mt-0.5 text-xs text-zinc-500">
              {result.recommendations_created} new recommendation{result.recommendations_created === 1 ? '' : 's'} ready
              for review in{' '}
              <Link to="/insights" className="font-medium text-zinc-800 underline underline-offset-2">
                AI Insights
              </Link>
              .
            </p>
          )}
          {result.agent?.results
            .filter((r) => r.is_enquiry)
            .map((r) => (
              <p key={r.message_id} className="mt-0.5 text-xs text-zinc-500">
                Enquiry agent: {humanize(r.outcome)}
                {r.reply_status === 'awaiting_approval' && ' — reply waiting for approval on '}
                {r.reply_status === 'completed' && ' — reply sent automatically.'}
                {r.reply_status === 'awaiting_approval' && (
                  <Link to="/" className="font-medium text-zinc-800 underline underline-offset-2">
                    Home
                  </Link>
                )}
                {r.alert_id != null && ' — stock needs manual check.'}
              </p>
            ))}
        </div>
        <DismissButton onClick={onDismiss} />
      </div>
      <ul className="divide-y divide-zinc-100">
        {Object.entries(result.components).map(([name, r]) => (
          <li key={name} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-xs">
            <span className="w-40 font-medium text-zinc-700">{COMPONENT_LABELS[name] ?? humanize(name)}</span>
            <Badge tone={STATUS_TONE[r.status] ?? 'neutral'}>{humanize(r.status)}</Badge>
            <span className="text-zinc-500">{componentDetail(name, r)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function DismissButton({ onClick }: { onClick: () => void }) {
  return (
    <button onClick={onClick} className="rounded p-0.5 text-zinc-400 hover:bg-zinc-100" aria-label="Dismiss">
      <X className="h-4 w-4" />
    </button>
  )
}
