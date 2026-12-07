import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Brain, ChevronRight, ClipboardList, History, Mail, MessagesSquare, Phone, Plus, Sparkles, Zap } from 'lucide-react'
import { ApiError, api } from '../api/client'
import type { Customer } from '../api/types'
import { EventList } from '../components/EventList'
import { RecommendationCard } from '../components/RecommendationCard'
import { TaskFormDialog } from '../components/TaskFormDialog'
import { TaskList } from '../components/TaskList'
import { Button } from '../components/ui/Controls'
import { MemoryPanel } from '../components/MemoryPanel'
import { Timeline } from '../components/Timeline'
import { PageHeader } from '../components/layout/PageHeader'
import { Avatar } from '../components/ui/Avatar'
import { StatusBadge } from '../components/ui/Badge'
import { Card } from '../components/ui/Card'
import { AsyncContent, EmptyState, ErrorState, LoadingRows } from '../components/ui/States'
import { useApi } from '../hooks/useApi'
import { formatDate, formatRelative, humanize } from '../lib/format'
import { NotFoundPage } from './NotFoundPage'

export function CustomerDetailPage() {
  const id = Number(useParams().customerId)
  const customer = useApi((s) => api.customer(id, s), [id])

  if (!Number.isInteger(id)) return <NotFoundPage />
  if (customer.error instanceof ApiError && customer.error.status === 404) {
    return <NotFoundPage title="Customer not found" backTo="/customers" />
  }
  if (customer.error) return <ErrorState error={customer.error} onRetry={customer.reload} />
  if (!customer.data) return <LoadingRows rows={8} />

  const c = customer.data
  return (
    <>
      <PageHeader back={{ to: '/customers', label: 'Customers' }} title={c.name} />

      <div className="mb-6 flex flex-wrap items-center gap-x-6 gap-y-3 rounded-lg border border-zinc-200 bg-white px-5 py-4">
        <Avatar name={c.name} size="lg" />
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-zinc-600">
          <span className="inline-flex items-center gap-1.5">
            <Phone className="h-3.5 w-3.5 text-zinc-400" /> {c.phone}
          </span>
          {c.email && (
            <span className="inline-flex items-center gap-1.5">
              <Mail className="h-3.5 w-3.5 text-zinc-400" /> {c.email}
            </span>
          )}
        </div>
        <dl className="ml-auto flex gap-6 text-sm">
          <Metric label="Conversations" value={c.conversation_count} />
          <Metric label="Open events" value={c.open_event_count} />
          <Metric label="Memories" value={c.active_memory_count} />
          <Metric label="Last activity" value={c.last_activity_at ? formatRelative(c.last_activity_at) : '—'} />
        </dl>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <CustomerRecommendations customerId={id} customerName={c.name} />
          <CustomerTasks customer={c} />
          <CustomerTimeline customerId={id} />
          <CustomerEvents customerId={id} />
        </div>
        <div className="space-y-6">
          <CustomerMemories customerId={id} />
          <CustomerConversations customerId={id} />
        </div>
      </div>
    </>
  )
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <dt className="text-[11px] text-zinc-400">{label}</dt>
      <dd className="font-semibold text-zinc-900 tabular-nums">{value}</dd>
    </div>
  )
}

function CustomerTimeline({ customerId }: { customerId: number }) {
  const [includeMessages, setIncludeMessages] = useState(false)
  const timeline = useApi((s) => api.customerTimeline(customerId, includeMessages, s), [customerId, includeMessages])

  return (
    <Card
      title="Activity timeline"
      description="Events, memories, summaries and conversations, newest first"
      action={
        <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-600">
          <input
            type="checkbox"
            checked={includeMessages}
            onChange={(e) => setIncludeMessages(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-zinc-300 accent-zinc-900"
          />
          Show messages
        </label>
      }
    >
      <div className="max-h-[560px] overflow-y-auto">
        <AsyncContent state={timeline} rows={6}>
          {(items) =>
            items.length ? (
              <Timeline items={items} />
            ) : (
              <EmptyState compact icon={History} title="No activity recorded" />
            )
          }
        </AsyncContent>
      </div>
    </Card>
  )
}

function CustomerEvents({ customerId }: { customerId: number }) {
  const events = useApi((s) => api.customerEvents(customerId, s), [customerId])
  return (
    <Card title="Business events" description="Extracted from this customer's messages, with source references">
      <AsyncContent state={events}>
        {(data) =>
          data.length ? (
            <EventList events={data} />
          ) : (
            <EmptyState compact icon={Zap} title="No business events yet" description="Events appear after conversations are processed." />
          )
        }
      </AsyncContent>
    </Card>
  )
}

function CustomerMemories({ customerId }: { customerId: number }) {
  const memories = useApi((s) => api.customerMemories(customerId, false, s), [customerId])
  return (
    <Card title="Customer memory" description="Active preferences, interests, commitments and context">
      <AsyncContent state={memories}>
        {(data) =>
          data.length ? (
            <MemoryPanel memories={data} />
          ) : (
            <EmptyState compact icon={Brain} title="No memories yet" description="Durable customer facts appear after processing." />
          )
        }
      </AsyncContent>
    </Card>
  )
}

function CustomerConversations({ customerId }: { customerId: number }) {
  const conversations = useApi((s) => api.customerConversations(customerId, s), [customerId])
  return (
    <Card title="Conversations">
      <AsyncContent state={conversations}>
        {(data) =>
          data.length ? (
            <ul className="divide-y divide-zinc-100">
              {data.map((conv) => (
                <li key={conv.id}>
                  <Link to={`/conversations/${conv.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-zinc-50">
                    <MessagesSquare className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-zinc-900">
                        Conversation #{conv.id} <span className="font-normal text-zinc-400">· {humanize(conv.channel)}</span>
                      </p>
                      <p className="text-[11px] text-zinc-400">
                        {conv.message_count} messages · started {formatDate(conv.created_at)}
                      </p>
                    </div>
                    <StatusBadge status={conv.status} />
                    <ChevronRight className="h-4 w-4 text-zinc-300" />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState compact icon={MessagesSquare} title="No conversations" />
          )
        }
      </AsyncContent>
    </Card>
  )
}

function CustomerRecommendations({ customerId, customerName }: { customerId: number; customerName: string }) {
  const recs = useApi((s) => api.recommendations({ customer_id: customerId }, s), [customerId])
  const [showAll, setShowAll] = useState(false)
  const visible = useMemo(
    () => (recs.data ?? []).filter((r) => showAll || r.status === 'pending' || r.status === 'deferred'),
    [recs.data, showAll],
  )

  return (
    <Card
      title="Recommendations"
      description={showAll ? 'All recommendations for this customer' : 'Pending and deferred'}
      action={
        <button onClick={() => setShowAll((v) => !v)} className="text-xs font-medium text-zinc-500 hover:text-zinc-900">
          {showAll ? 'Show open only' : 'Show all'}
        </button>
      }
    >
      <AsyncContent state={recs}>
        {() =>
          visible.length ? (
            <div className="divide-y divide-zinc-100">
              {visible.map((rec) => (
                <RecommendationCard key={rec.id} recommendation={rec} customerName={customerName} onChanged={recs.reload} />
              ))}
            </div>
          ) : (
            <EmptyState compact icon={Sparkles} title={showAll ? 'No recommendations yet' : 'No open recommendations'} />
          )
        }
      </AsyncContent>
    </Card>
  )
}

function CustomerTasks({ customer }: { customer: Customer }) {
  const customerId = customer.id
  const tasks = useApi((s) => api.tasks({ customer_id: customerId }, s), [customerId])
  const [creating, setCreating] = useState(false)
  const names = useMemo(() => new Map([[customer.id, customer.name]]), [customer])

  return (
    <Card
      title="Tasks & follow-ups"
      action={
        <Button size="sm" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setCreating(true)}>
          New task
        </Button>
      }
    >
      <AsyncContent state={tasks}>
        {(data) =>
          data.length ? (
            <TaskList
              tasks={data}
              customers={[customer]}
              customerNames={names}
              onChanged={tasks.reload}
              showCustomer={false}
            />
          ) : (
            <EmptyState compact icon={ClipboardList} title="No tasks for this customer" />
          )
        }
      </AsyncContent>
      {creating && (
        <TaskFormDialog
          defaultCustomerId={customerId}
          customers={[customer]}
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false)
            tasks.reload()
          }}
        />
      )}
    </Card>
  )
}
