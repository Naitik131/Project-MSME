import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, ChevronDown, Clock, Lightbulb, Quote, ShieldCheck, X } from 'lucide-react'
import { api } from '../api/client'
import type { Priority, Recommendation } from '../api/types'
import { useAction } from '../hooks/useAction'
import { formatDateTime, formatDueDate, todayISO } from '../lib/format'
import { recommendationTypeLabel } from '../lib/workflowStyles'
import { PriorityBadge, RecommendationStatusBadge, TaskStatusBadge } from './ui/Badge'
import { Button, Dialog, Field, InlineError, inputClass } from './ui/Controls'

type Mode = 'approve' | 'reject' | 'defer'

export function RecommendationCard({
  recommendation: rec,
  customerName,
  onChanged,
  defaultExpanded = false,
}: {
  recommendation: Recommendation
  customerName?: string
  onChanged: () => void
  defaultExpanded?: boolean
}) {
  const [expanded, setExpanded] = useState(defaultExpanded)
  const [mode, setMode] = useState<Mode | null>(null)
  const actionable = rec.status === 'pending' || rec.status === 'deferred'

  return (
    <article className="px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium tracking-wide text-zinc-400 uppercase">
              {recommendationTypeLabel(rec.recommendation_type)}
            </span>
            <PriorityBadge priority={rec.priority} />
            <RecommendationStatusBadge status={rec.status} />
          </div>
          <h3 className="text-sm font-semibold text-zinc-900">{rec.title}</h3>
          <p className="mt-1 text-sm leading-relaxed text-zinc-600">{rec.description}</p>
        </div>

        {actionable && (
          <div className="flex shrink-0 gap-1.5">
            <Button size="sm" variant="primary" icon={<Check className="h-3.5 w-3.5" />} onClick={() => setMode('approve')}>
              Approve
            </Button>
            <Button size="sm" icon={<Clock className="h-3.5 w-3.5" />} onClick={() => setMode('defer')}>
              Defer
            </Button>
            <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} onClick={() => setMode('reject')}>
              Reject
            </Button>
          </div>
        )}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-zinc-400">
        <span>Suggested {formatDateTime(rec.created_at)}</span>
        <Link to={`/customers/${rec.customer_id}`} className="hover:text-zinc-700">
          {customerName ?? `Customer #${rec.customer_id}`}
        </Link>
        {rec.conversation_id != null && (
          <Link
            to={`/conversations/${rec.conversation_id}${rec.source_message_id ? `#message-${rec.source_message_id}` : ''}`}
            className="hover:text-zinc-700"
          >
            Conversation #{rec.conversation_id}
            {rec.source_message_id ? ` · message #${rec.source_message_id}` : ''}
          </Link>
        )}
        <button
          onClick={() => setExpanded((v) => !v)}
          className="inline-flex items-center gap-0.5 font-medium text-zinc-500 hover:text-zinc-800"
          aria-expanded={expanded}
        >
          Evidence <ChevronDown className={`h-3 w-3 transition-transform ${expanded ? 'rotate-180' : ''}`} />
        </button>
      </div>

      {expanded && <EvidencePanel rec={rec} />}

      {rec.status !== 'pending' && rec.decided_at && (
        <p className="mt-2 text-xs text-zinc-500">
          {rec.status.charAt(0).toUpperCase() + rec.status.slice(1)} by {rec.decided_by ?? 'owner'} on{' '}
          {formatDateTime(rec.decided_at)}
          {rec.deferred_until && ` · until ${formatDueDate(rec.deferred_until)}`}
          {rec.decision_notes && <> · “{rec.decision_notes}”</>}
          {rec.task_id != null && (
            <>
              {' · '}
              <Link to="/tasks" className="font-medium text-zinc-700 hover:underline">
                Task #{rec.task_id}
              </Link>{' '}
              {rec.task_status && <TaskStatusBadge status={rec.task_status} />}
            </>
          )}
        </p>
      )}

      {mode && (
        <DecisionDialog
          mode={mode}
          rec={rec}
          onClose={() => setMode(null)}
          onDone={() => {
            setMode(null)
            onChanged()
          }}
        />
      )}
    </article>
  )
}

function EvidencePanel({ rec }: { rec: Recommendation }) {
  const ev = rec.evidence
  return (
    <div className="mt-3 grid gap-3 rounded-md border border-zinc-200 bg-zinc-50/60 p-3.5 text-xs sm:grid-cols-2">
      <div>
        <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-zinc-700">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" /> Recorded facts
        </p>
        <dl className="space-y-1">
          {ev.facts.map((f) => (
            <div key={f.label} className="flex gap-2">
              <dt className="w-28 shrink-0 text-zinc-400">{f.label}</dt>
              <dd className="text-zinc-700">{f.value}</dd>
            </div>
          ))}
        </dl>
        {ev.source_quote && (
          <p className="mt-2 flex gap-1.5 text-zinc-600 italic">
            <Quote className="mt-0.5 h-3 w-3 shrink-0 text-zinc-300" />
            {ev.source_quote}
          </p>
        )}
        {ev.source_message_excerpt && (
          <p className="mt-2 rounded border border-zinc-200 bg-white px-2.5 py-1.5 text-zinc-600">
            <span className="mb-0.5 block text-[10px] font-medium tracking-wide text-zinc-400 uppercase">
              Source message
            </span>
            {ev.source_message_excerpt}
          </p>
        )}
      </div>
      <div>
        <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-zinc-700">
          <Lightbulb className="h-3.5 w-3.5 text-amber-500" /> Why this is suggested (inference)
        </p>
        <p className="leading-relaxed text-zinc-600">{ev.inference ?? '—'}</p>
        {ev.extraction_confidence != null && (
          <p className="mt-2 text-zinc-400">
            AI extraction confidence: {Math.round(ev.extraction_confidence * 100)}%
          </p>
        )}
      </div>
    </div>
  )
}

function DecisionDialog({
  mode,
  rec,
  onClose,
  onDone,
}: {
  mode: Mode
  rec: Recommendation
  onClose: () => void
  onDone: () => void
}) {
  const [notes, setNotes] = useState('')
  const [createTask, setCreateTask] = useState(true)
  const [taskTitle, setTaskTitle] = useState(rec.title)
  const [dueDate, setDueDate] = useState('')
  const [priority, setPriority] = useState<Priority>((rec.priority as Priority) ?? 'medium')
  const [deferUntil, setDeferUntil] = useState(todayISO(7))

  const action = useAction(async () => {
    const trimmed = notes.trim() || undefined
    if (mode === 'approve') {
      await api.approveRecommendation(rec.id, {
        notes: trimmed,
        create_task: createTask,
        task_title: createTask ? taskTitle.trim() || undefined : undefined,
        task_priority: createTask ? priority : undefined,
        due_date: createTask && dueDate ? dueDate : null,
      })
    } else if (mode === 'reject') {
      await api.rejectRecommendation(rec.id, trimmed)
    } else {
      await api.deferRecommendation(rec.id, { notes: trimmed, deferred_until: deferUntil || null })
    }
    onDone()
  })

  const titles: Record<Mode, string> = {
    approve: 'Approve recommendation',
    reject: 'Reject recommendation',
    defer: 'Defer recommendation',
  }

  return (
    <Dialog
      open
      title={titles[mode]}
      description={rec.title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose} disabled={action.pending}>
            Cancel
          </Button>
          <Button variant={mode === 'reject' ? 'danger' : 'primary'} loading={action.pending} onClick={() => action.run()}>
            {mode === 'approve' ? 'Approve' : mode === 'reject' ? 'Reject' : 'Defer'}
          </Button>
        </>
      }
    >
      {mode === 'approve' && (
        <>
          <p className="rounded-md border border-zinc-200 bg-zinc-50 px-3 py-2 text-xs leading-relaxed text-zinc-600">
            Approving only creates an internal follow-up task. No message is sent, and no order, payment or
            inventory record is changed.
          </p>
          <label className="flex items-center gap-2 text-sm text-zinc-700">
            <input
              type="checkbox"
              checked={createTask}
              onChange={(e) => setCreateTask(e.target.checked)}
              className="h-3.5 w-3.5 accent-zinc-900"
            />
            Create a follow-up task
          </label>
          {createTask && (
            <>
              <Field label="Task title">
                <input className={inputClass} value={taskTitle} maxLength={200} onChange={(e) => setTaskTitle(e.target.value)} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Due date" hint="Optional">
                  <input type="date" className={inputClass} value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
                </Field>
                <Field label="Priority">
                  <select className={inputClass} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </Field>
              </div>
            </>
          )}
        </>
      )}

      {mode === 'defer' && (
        <Field label="Defer until" hint="Optional. Must be a future date.">
          <input
            type="date"
            className={inputClass}
            min={todayISO(1)}
            value={deferUntil}
            onChange={(e) => setDeferUntil(e.target.value)}
          />
        </Field>
      )}

      {mode === 'reject' && (
        <p className="text-xs text-zinc-500">
          Rejected recommendations are kept for the record and will not be suggested again. They cannot be approved
          later; create a task manually if follow-up becomes necessary.
        </p>
      )}

      <Field label={mode === 'reject' ? 'Reason' : 'Notes'} hint="Optional. Stored in the audit history.">
        <textarea
          className={`${inputClass} min-h-[72px]`}
          value={notes}
          maxLength={1000}
          onChange={(e) => setNotes(e.target.value)}
        />
      </Field>

      <InlineError error={action.error} />
    </Dialog>
  )
}
