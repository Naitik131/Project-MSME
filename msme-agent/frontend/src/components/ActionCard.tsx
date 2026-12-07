import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Bot, Check, Play, RotateCcw, Send, X } from 'lucide-react'
import { api } from '../api/client'
import type { Action } from '../api/types'
import { useAction } from '../hooks/useAction'
import { ACTION_STATUS_META, MAX_ATTEMPTS, actionLabel } from '../lib/actionStyles'
import { formatRelative } from '../lib/format'
import { Badge } from './ui/Badge'
import { Button, InlineError } from './ui/Controls'

function str(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function SuggestedContent({ action }: { action: Action }) {
  const body = str(action.input.body)
  const data = action.result?.data ?? {}

  if (action.action_name === 'mock.check_inventory') {
    const found = data.found === true
    return (
      <p className="text-sm text-zinc-700">
        Product: <span className="font-medium">{str(action.input.product)}</span>
        {action.status === 'completed' && (
          <span className="text-zinc-500">
            {' — '}
            {found
              ? `${String(data.available_sqft)} sqft${data.stock_verified ? ' (verified)' : ' (not verified)'}`
              : data.ambiguous
                ? 'ambiguous match'
                : 'not found'}
          </span>
        )}
      </p>
    )
  }
  if (body) {
    return (
      <blockquote className="rounded-md border-l-2 border-zinc-300 bg-zinc-50 px-3 py-2 text-sm whitespace-pre-wrap text-zinc-800">
        {body}
      </blockquote>
    )
  }
  const entries = Object.entries(action.input).filter(([k]) => k !== 'rationale')
  if (!entries.length) return null
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-zinc-500">{k}</dt>
          <dd className="truncate text-zinc-800">{typeof v === 'string' ? v : JSON.stringify(v)}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ActionCard({
  action,
  customerName,
  onChanged,
}: {
  action: Action
  customerName?: string
  onChanged: () => void
}) {
  const run = useAction(
    useCallback(
      async (op: 'approve' | 'approve_execute' | 'reject' | 'execute') => {
        if (op === 'reject') await api.rejectAction(action.id)
        if (op === 'approve' || op === 'approve_execute') await api.approveAction(action.id)
        if (op === 'execute' || op === 'approve_execute') await api.executeAction(action.id)
      },
      [action.id],
    ),
  )
  const act = async (op: Parameters<typeof run.run>[0]) => {
    await run.run(op)
    onChanged()
  }

  const status = ACTION_STATUS_META[action.status] ?? { label: action.status, tone: 'neutral' as const }
  const isWrite = action.permission === 'write'
  const rationale = str(action.input.rationale)
  const canRetry = action.status === 'failed' && action.attempts < MAX_ATTEMPTS
  const ready = action.status === 'approved' || (action.status === 'proposed' && !action.requires_approval)

  return (
    <article className="space-y-3 px-5 py-4">
      <header className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="text-sm font-semibold text-zinc-900">{actionLabel(action.action_name)}</span>
        <Badge tone={status.tone}>{status.label}</Badge>
        {action.autonomous && <Badge tone="violet">Autonomous</Badge>}
        <Badge tone={isWrite ? 'amber' : 'blue'}>{action.permission}</Badge>
        <span className="ml-auto flex items-center gap-1 text-[11px] text-zinc-400">
          {action.initiated_by !== 'owner' && <Bot className="h-3 w-3" />}
          {action.initiated_by} · #{action.id} · {formatRelative(action.completed_at ?? action.created_at)}
        </span>
      </header>

      {(action.customer_id || action.conversation_id) && (
        <p className="text-xs text-zinc-500">
          {action.customer_id && (
            <Link to={`/customers/${action.customer_id}`} className="font-medium text-zinc-700 hover:underline">
              {customerName ?? `Customer #${action.customer_id}`}
            </Link>
          )}
          {action.customer_id && action.conversation_id && ' · '}
          {action.conversation_id && (
            <Link to={`/conversations/${action.conversation_id}`} className="hover:underline">
              Conversation #{action.conversation_id}
            </Link>
          )}
        </p>
      )}

      <SuggestedContent action={action} />
      {rationale && <p className="text-[11px] text-zinc-500">{rationale}</p>}

      {action.error && (
        <p className="flex items-start gap-1.5 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            {action.error}
            <span className="block text-rose-500">
              Attempt {action.attempts} of {MAX_ATTEMPTS}
              {!canRetry && action.status === 'failed' && ' — retry limit reached, handle manually'}
            </span>
          </span>
        </p>
      )}
      {action.status === 'completed' && action.result?.external_id && (
        <p className="text-[11px] text-emerald-700">Verified · reference {action.result.external_id}</p>
      )}

      <InlineError error={run.error} />

      <div className="flex flex-wrap gap-2">
        {action.status === 'awaiting_approval' && (
          <>
            <Button
              size="sm"
              variant="primary"
              icon={isWrite ? <Send className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              loading={run.pending}
              onClick={() => act('approve_execute')}
            >
              {isWrite ? 'Approve & send' : 'Approve & run'}
            </Button>
            <Button size="sm" icon={<Check className="h-3.5 w-3.5" />} disabled={run.pending} onClick={() => act('approve')}>
              Approve only
            </Button>
            <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} disabled={run.pending} onClick={() => act('reject')}>
              Reject
            </Button>
          </>
        )}
        {ready && (
          <>
            <Button size="sm" variant="primary" icon={<Play className="h-3.5 w-3.5" />} loading={run.pending} onClick={() => act('execute')}>
              Execute
            </Button>
            {action.status === 'proposed' && (
              <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} disabled={run.pending} onClick={() => act('reject')}>
                Reject
              </Button>
            )}
          </>
        )}
        {canRetry && (
          <Button size="sm" icon={<RotateCcw className="h-3.5 w-3.5" />} loading={run.pending} onClick={() => act('execute')}>
            Retry
          </Button>
        )}
      </div>
    </article>
  )
}
