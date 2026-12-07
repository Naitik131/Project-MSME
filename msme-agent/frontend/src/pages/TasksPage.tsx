import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertCircle, CalendarClock, ClipboardList, ListTodo, Plus } from 'lucide-react'
import { api } from '../api/client'
import { TaskFormDialog } from '../components/TaskFormDialog'
import { TaskList } from '../components/TaskList'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { Button, Select } from '../components/ui/Controls'
import { StatCard } from '../components/ui/StatCard'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { Tabs } from '../components/ui/Tabs'
import { useApi } from '../hooks/useApi'
import { useCustomers } from '../hooks/useCustomerNames'

const VIEWS = [
  { value: 'active', label: 'Active' },
  { value: 'overdue', label: 'Overdue' },
  { value: 'open', label: 'Open' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'completed', label: 'Completed' },
  { value: 'cancelled', label: 'Cancelled' },
  { value: 'all', label: 'All' },
]

const ACTIVE = new Set(['open', 'in_progress'])

export function TasksPage() {
  const [params, setParams] = useSearchParams()
  const view = params.get('view') ?? 'active'
  const priority = params.get('priority') ?? 'all'
  const customers = useCustomers()
  const [creating, setCreating] = useState(false)

  const setFilter = (key: string, value: string, fallback: string) => {
    const next = new URLSearchParams(params)
    if (value === fallback) next.delete(key)
    else next.set(key, value)
    setParams(next, { replace: true })
  }

  const list = useApi(
    (s) =>
      api.tasks(
        {
          status: ['open', 'in_progress', 'completed', 'cancelled'].includes(view) ? view : undefined,
          overdue: view === 'overdue' ? true : undefined,
          priority: priority === 'all' ? undefined : priority,
        },
        s,
      ),
    [view, priority],
  )
  const summary = useApi((s) => api.workflowSummary(s), [list.data])
  const rows = (list.data ?? []).filter((t) => view !== 'active' || ACTIVE.has(t.status))

  return (
    <>
      <PageHeader
        title="Tasks & Follow-ups"
        description="Internal follow-ups for you and your team. Tasks never contact customers or change records on their own."
        actions={
          <Button variant="primary" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setCreating(true)}>
            New task
          </Button>
        }
      />

      <div className="mb-6 grid grid-cols-3 gap-3">
        <StatCard label="Open tasks" value={summary.data?.open_tasks ?? null} icon={ListTodo} loading={!summary.data && summary.loading} />
        <StatCard label="Due today" value={summary.data?.due_today_tasks ?? null} icon={CalendarClock} loading={!summary.data && summary.loading} />
        <StatCard label="Overdue" value={summary.data?.overdue_tasks ?? null} icon={AlertCircle} loading={!summary.data && summary.loading} />
      </div>

      <Card
        title={
          <Tabs
            tabs={VIEWS.map((v) => ({ ...v, count: v.value === 'overdue' ? summary.data?.overdue_tasks : undefined }))}
            value={view}
            onChange={(v) => setFilter('view', v, 'active')}
          />
        }
        action={
          <Select
            label="Priority"
            value={priority}
            onChange={(v) => setFilter('priority', v, 'all')}
            options={[
              { value: 'all', label: 'All priorities' },
              { value: 'high', label: 'High' },
              { value: 'medium', label: 'Medium' },
              { value: 'low', label: 'Low' },
            ]}
          />
        }
      >
        <AsyncContent state={list} rows={6}>
          {() =>
            rows.length ? (
              <TaskList tasks={rows} customers={customers.data} customerNames={customers.names} onChanged={list.reload} />
            ) : (
              <EmptyState
                icon={ClipboardList}
                title={view === 'overdue' ? 'No overdue tasks' : 'No tasks here'}
                description="Create a task manually, or approve a recommendation in AI Insights."
              />
            )
          }
        </AsyncContent>
      </Card>

      {creating && (
        <TaskFormDialog
          customers={customers.data}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false)
            list.reload()
          }}
        />
      )}
    </>
  )
}
