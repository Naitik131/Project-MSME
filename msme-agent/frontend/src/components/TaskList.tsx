import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, CalendarDays, Check, Pencil, Play, X } from 'lucide-react'
import { api } from '../api/client'
import type { Customer, Task } from '../api/types'
import { useAction } from '../hooks/useAction'
import { daysUntil, formatDueDate } from '../lib/format'
import { PriorityBadge, TaskStatusBadge } from './ui/Badge'
import { Button, Dialog, Field, InlineError, inputClass } from './ui/Controls'
import { TaskFormDialog } from './TaskFormDialog'

export function DueDate({ task }: { task: Task }) {
  if (!task.due_date) return <span className="text-zinc-300">No due date</span>
  const days = daysUntil(task.due_date)
  const active = task.status === 'open' || task.status === 'in_progress'
  if (task.is_overdue) {
    return (
      <span className="inline-flex items-center gap-1 font-medium text-rose-600">
        <AlertCircle className="h-3.5 w-3.5" /> Overdue · {formatDueDate(task.due_date)}
      </span>
    )
  }
  return (
    <span className={`inline-flex items-center gap-1 ${active && days === 0 ? 'font-medium text-amber-700' : 'text-zinc-500'}`}>
      <CalendarDays className="h-3.5 w-3.5" />
      {active && days === 0 ? 'Due today' : formatDueDate(task.due_date)}
    </span>
  )
}

export function TaskList({
  tasks,
  customers,
  customerNames,
  onChanged,
  showCustomer = true,
  compact = false,
}: {
  tasks: Task[]
  customers?: Customer[]
  customerNames: Map<number, string>
  onChanged: () => void
  showCustomer?: boolean
  compact?: boolean
}) {
  return (
    <ul className="divide-y divide-zinc-100">
      {tasks.map((task) => (
        <TaskRow
          key={task.id}
          task={task}
          customers={customers}
          customerName={customerNames.get(task.customer_id)}
          onChanged={onChanged}
          showCustomer={showCustomer}
          compact={compact}
        />
      ))}
    </ul>
  )
}

function TaskRow({
  task,
  customers,
  customerName,
  onChanged,
  showCustomer,
  compact,
}: {
  task: Task
  customers?: Customer[]
  customerName?: string
  onChanged: () => void
  showCustomer: boolean
  compact: boolean
}) {
  const [editing, setEditing] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const active = task.status === 'open' || task.status === 'in_progress'

  const start = useAction(async () => {
    await api.startTask(task.id)
    onChanged()
  })
  const complete = useAction(async () => {
    await api.completeTask(task.id)
    onChanged()
  })
  const error = start.error ?? complete.error

  return (
    <li className={`px-5 py-3.5 ${task.is_overdue ? 'bg-rose-50/40' : ''}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className={`text-sm font-medium ${active ? 'text-zinc-900' : 'text-zinc-500 line-through decoration-zinc-300'}`}>
              {task.title}
            </p>
            <TaskStatusBadge status={task.status} />
            {!compact && <PriorityBadge priority={task.priority} />}
          </div>
          {!compact && task.description && (
            <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-zinc-500">{task.description}</p>
          )}
          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-zinc-400">
            <DueDate task={task} />
            {showCustomer && (
              <Link to={`/customers/${task.customer_id}`} className="hover:text-zinc-700">
                {customerName ?? `Customer #${task.customer_id}`}
              </Link>
            )}
            {task.conversation_id != null && (
              <Link to={`/conversations/${task.conversation_id}`} className="hover:text-zinc-700">
                Conversation #{task.conversation_id}
              </Link>
            )}
            {task.recommendation_id != null && (
              <Link to="/insights?status=approved" className="hover:text-zinc-700">
                From recommendation #{task.recommendation_id}
              </Link>
            )}
          </div>
        </div>

        {active && (
          <div className="flex shrink-0 gap-1.5">
            {task.status === 'open' && !compact && (
              <Button size="sm" variant="ghost" icon={<Play className="h-3.5 w-3.5" />} loading={start.pending} onClick={() => start.run()}>
                Start
              </Button>
            )}
            <Button size="sm" icon={<Check className="h-3.5 w-3.5" />} loading={complete.pending} onClick={() => complete.run()}>
              Complete
            </Button>
            {!compact && (
              <>
                <Button size="sm" variant="ghost" aria-label="Edit task" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEditing(true)} />
                <Button size="sm" variant="ghost" aria-label="Cancel task" icon={<X className="h-3.5 w-3.5" />} onClick={() => setCancelling(true)} />
              </>
            )}
          </div>
        )}
      </div>
      {error && (
        <div className="mt-2">
          <InlineError error={error} />
        </div>
      )}

      {editing && (
        <TaskFormDialog
          task={task}
          customers={customers}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false)
            onChanged()
          }}
        />
      )}
      {cancelling && (
        <CancelTaskDialog
          task={task}
          onClose={() => setCancelling(false)}
          onDone={() => {
            setCancelling(false)
            onChanged()
          }}
        />
      )}
    </li>
  )
}

function CancelTaskDialog({ task, onClose, onDone }: { task: Task; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState('')
  const cancel = useAction(async () => {
    await api.cancelTask(task.id, reason.trim() || undefined)
    onDone()
  })
  return (
    <Dialog
      open
      title="Cancel task"
      description={task.title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose} disabled={cancel.pending}>
            Keep task
          </Button>
          <Button variant="danger" loading={cancel.pending} onClick={() => cancel.run()}>
            Cancel task
          </Button>
        </>
      }
    >
      <Field label="Reason" hint="Optional. Stored in the audit history.">
        <textarea className={`${inputClass} min-h-[72px]`} value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <InlineError error={cancel.error} />
    </Dialog>
  )
}
