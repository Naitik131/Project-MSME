import { useState } from 'react'
import { api } from '../api/client'
import type { Customer, Priority, Task } from '../api/types'
import { useAction } from '../hooks/useAction'
import { useApi } from '../hooks/useApi'
import { Button, Dialog, Field, InlineError, inputClass } from './ui/Controls'

/** Create a task (no `task`) or edit an existing active task. */
export function TaskFormDialog({
  task,
  customers,
  defaultCustomerId,
  defaultConversationId,
  onClose,
  onSaved,
}: {
  task?: Task
  customers?: Customer[]
  defaultCustomerId?: number
  defaultConversationId?: number
  onClose: () => void
  onSaved: (task: Task) => void
}) {
  const editing = task !== undefined
  const [title, setTitle] = useState(task?.title ?? '')
  const [description, setDescription] = useState(task?.description ?? '')
  const [customerId, setCustomerId] = useState<number | ''>(task?.customer_id ?? defaultCustomerId ?? '')
  const [conversationId, setConversationId] = useState<number | ''>(
    task?.conversation_id ?? defaultConversationId ?? '',
  )
  const [dueDate, setDueDate] = useState(task?.due_date ?? '')
  const [priority, setPriority] = useState<Priority>((task?.priority as Priority) ?? 'medium')

  const conversations = useApi(
    (s) => (customerId === '' ? Promise.resolve([]) : api.customerConversations(customerId, s)),
    [customerId],
  )

  const save = useAction(async () => {
    const fields = {
      title: title.trim(),
      description: description.trim(),
      conversation_id: conversationId === '' ? null : conversationId,
      due_date: dueDate || null,
      priority,
    }
    const saved = editing
      ? await api.updateTask(task.id, fields)
      : await api.createTask({ ...fields, customer_id: customerId as number })
    onSaved(saved)
  })

  const canSave = title.trim() !== '' && customerId !== ''

  return (
    <Dialog
      open
      title={editing ? 'Edit task' : 'New follow-up task'}
      description="Tasks are internal reminders. Nothing is sent to the customer."
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose} disabled={save.pending}>
            Cancel
          </Button>
          <Button variant="primary" loading={save.pending} disabled={!canSave} onClick={() => save.run()}>
            {editing ? 'Save changes' : 'Create task'}
          </Button>
        </>
      }
    >
      <Field label="Title">
        <input
          className={inputClass}
          value={title}
          maxLength={200}
          placeholder="e.g. Call to confirm delivery date"
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>

      <Field label="Customer">
        <select
          className={inputClass}
          value={customerId}
          disabled={editing || defaultCustomerId !== undefined}
          onChange={(e) => {
            setCustomerId(e.target.value ? Number(e.target.value) : '')
            setConversationId('')
          }}
        >
          <option value="">Select a customer…</option>
          {(customers ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} · {c.phone}
            </option>
          ))}
          {editing && !customers?.some((c) => c.id === task.customer_id) && (
            <option value={task.customer_id}>Customer #{task.customer_id}</option>
          )}
        </select>
      </Field>

      <Field label="Related conversation" hint="Optional">
        <select
          className={inputClass}
          value={conversationId}
          disabled={customerId === '' || conversations.loading}
          onChange={(e) => setConversationId(e.target.value ? Number(e.target.value) : '')}
        >
          <option value="">None</option>
          {(conversations.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              Conversation #{c.id} · {c.message_count} messages
            </option>
          ))}
        </select>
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

      <Field label="Description" hint="Optional">
        <textarea
          className={`${inputClass} min-h-[80px]`}
          value={description}
          maxLength={5000}
          onChange={(e) => setDescription(e.target.value)}
        />
      </Field>

      <InlineError error={save.error ?? conversations.error} />
    </Dialog>
  )
}
