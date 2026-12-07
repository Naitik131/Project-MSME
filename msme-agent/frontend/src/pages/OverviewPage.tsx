import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  ClipboardList,
  ListTodo,
  MessageSquareText,
  MessagesSquare,
  Sparkles,
  TimerOff,
  Users,
  Zap,
} from 'lucide-react'
import { LIST_LIMIT, api } from '../api/client'
import type { BusinessEvent, Conversation, Customer, Recommendation } from '../api/types'
import { TaskList } from '../components/TaskList'
import { PriorityBadge } from '../components/ui/Badge'
import { recommendationTypeLabel } from '../lib/workflowStyles'
import { ConversationTable } from '../components/ConversationTable'
import { EventList } from '../components/EventList'
import { PageHeader } from '../components/layout/PageHeader'
import { Avatar } from '../components/ui/Avatar'
import { Card } from '../components/ui/Card'
import { StatCard } from '../components/ui/StatCard'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { useApi } from '../hooks/useApi'
import { useCustomers } from '../hooks/useCustomerNames'
import { ATTENTION_EVENT_TYPES, TONE_BAR, eventMeta } from '../lib/eventStyles'
import { formatRelative, parseDate } from '../lib/format'

const EVENTS_WINDOW = 500

function countLabel(n: number, limit: number) {
  return n >= limit ? `${limit}+` : n.toLocaleString()
}

function byLatest<T>(items: T[], key: (item: T) => string | null) {
  return [...items]
    .filter((i) => key(i))
    .sort((a, b) => (parseDate(key(b))?.getTime() ?? 0) - (parseDate(key(a))?.getTime() ?? 0))
}

export function OverviewPage() {
  const customers = useCustomers()
  const conversations = useApi((s) => api.conversations(s), [])
  const events = useApi((s) => api.events(EVENTS_WINDOW, s), [])
  const workflow = useApi((s) => api.workflowSummary(s), [])
  const pendingRecs = useApi((s) => api.recommendations({ status: 'pending', limit: 5 }, s), [])
  const upcoming = useApi((s) => api.tasks({}, s), [])
  const upcomingActive = (upcoming.data ?? [])
    .filter((t) => t.status === 'open' || t.status === 'in_progress')
    .slice(0, 5)

  const stats = useMemo(() => {
    const c = customers.data
    const v = conversations.data
    return {
      customers: c ? countLabel(c.length, LIST_LIMIT) : null,
      conversations: v ? countLabel(v.length, LIST_LIMIT) : null,
      messages: v ? v.reduce((sum, x) => sum + x.message_count, 0).toLocaleString() : null,
      openEvents: c ? c.reduce((sum, x) => sum + x.open_event_count, 0).toLocaleString() : null,
    }
  }, [customers.data, conversations.data])

  return (
    <>
      <PageHeader title="Analysis" description="A snapshot of customers, conversations and business events recorded so far." />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Customers" value={stats.customers} icon={Users} loading={customers.loading && !customers.data} />
        <StatCard label="Conversations" value={stats.conversations} icon={MessagesSquare} loading={conversations.loading && !conversations.data} />
        <StatCard label="Messages" value={stats.messages} icon={MessageSquareText} loading={conversations.loading && !conversations.data} />
        <StatCard
          label="Open business events"
          value={stats.openEvents}
          icon={Zap}
          hint="Status open, across all customers"
          loading={customers.loading && !customers.data}
        />
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatCard
          label="Pending recommendations"
          value={workflow.data?.pending_recommendations ?? null}
          icon={Sparkles}
          hint="Awaiting your decision"
          loading={workflow.loading && !workflow.data}
        />
        <StatCard
          label="Open tasks"
          value={workflow.data?.open_tasks ?? null}
          icon={ListTodo}
          hint="Open or in progress"
          loading={workflow.loading && !workflow.data}
        />
        <StatCard
          label="Overdue tasks"
          value={workflow.data?.overdue_tasks ?? null}
          icon={TimerOff}
          hint="Past due date, not completed"
          loading={workflow.loading && !workflow.data}
        />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card
          title="Recent recommendations"
          description="Pending your decision"
          action={
            <Link to="/insights" className="inline-flex items-center gap-1 text-xs font-medium text-zinc-500 hover:text-zinc-900">
              Review <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          }
        >
          <AsyncContent state={pendingRecs}>
            {(data) => <RecentRecommendations recs={data} names={customers.names} />}
          </AsyncContent>
        </Card>

        <Card
          title="Upcoming follow-ups"
          description="Active tasks, earliest due first"
          action={
            <Link to="/tasks" className="inline-flex items-center gap-1 text-xs font-medium text-zinc-500 hover:text-zinc-900">
              All tasks <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          }
        >
          <AsyncContent state={upcoming}>
            {() =>
              upcomingActive.length ? (
                <TaskList
                  tasks={upcomingActive}
                  customerNames={customers.names}
                  onChanged={() => {
                    upcoming.reload()
                    workflow.reload()
                  }}
                  compact
                />
              ) : (
                <EmptyState compact icon={ClipboardList} title="No open follow-ups" />
              )
            }
          </AsyncContent>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card
            title="Important business updates"
            description="Open orders, payments, deliveries, complaints and follow-ups"
          >
            <AsyncContent state={events}>
              {(data) => <ImportantUpdates events={data} names={customers.names} />}
            </AsyncContent>
          </Card>

          <Card title="Recent business events" description="Latest events extracted from conversations">
            <AsyncContent state={events}>
              {(data) =>
                data.length ? (
                  <EventList events={data.slice(0, 6)} customerNames={customers.names} compact />
                ) : (
                  <EmptyState compact title="No business events yet" description="Events appear after conversations are processed." />
                )
              }
            </AsyncContent>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Recent customer activity">
            <AsyncContent state={customers}>{(data) => <RecentCustomers customers={data} />}</AsyncContent>
          </Card>

          <Card
            title="Event mix"
            description={events.data && events.data.length >= EVENTS_WINDOW ? `Latest ${EVENTS_WINDOW} events` : 'All recorded events'}
          >
            <AsyncContent state={events}>{(data) => <EventMix events={data} />}</AsyncContent>
          </Card>
        </div>
      </div>

      <Card
        className="mt-6"
        title="Recent conversations"
        action={
          <Link to="/conversations" className="inline-flex items-center gap-1 text-xs font-medium text-zinc-500 hover:text-zinc-900">
            View all <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        }
      >
        <AsyncContent state={conversations}>
          {(data) => <RecentConversations conversations={data} names={customers.names} />}
        </AsyncContent>
      </Card>
    </>
  )
}

function ImportantUpdates({ events, names }: { events: BusinessEvent[]; names: Map<number, string> }) {
  const important = events.filter((e) => e.status === 'open' && ATTENTION_EVENT_TYPES.has(e.event_type)).slice(0, 5)
  if (!important.length) {
    return (
      <EmptyState
        compact
        icon={AlertCircle}
        title="Nothing needs attention"
        description="No open orders, payments, deliveries, complaints or follow-ups have been recorded."
      />
    )
  }
  return <EventList events={important} customerNames={names} />
}

function RecentCustomers({ customers }: { customers: Customer[] }) {
  const recent = byLatest(customers, (c) => c.last_activity_at).slice(0, 6)
  if (!recent.length) return <EmptyState compact title="No customer activity yet" />
  return (
    <ul className="divide-y divide-zinc-100">
      {recent.map((c) => (
        <li key={c.id}>
          <Link to={`/customers/${c.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-zinc-50">
            <Avatar name={c.name} size="sm" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-zinc-900">{c.name}</p>
              <p className="text-[11px] text-zinc-400">
                {c.conversation_count} conversation{c.conversation_count === 1 ? '' : 's'} · {c.open_event_count} open event
                {c.open_event_count === 1 ? '' : 's'}
              </p>
            </div>
            <span className="text-[11px] whitespace-nowrap text-zinc-400">{formatRelative(c.last_activity_at)}</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

function EventMix({ events }: { events: BusinessEvent[] }) {
  if (!events.length) return <EmptyState compact title="No events to chart" />
  const counts = new Map<string, number>()
  for (const e of events) counts.set(e.event_type, (counts.get(e.event_type) ?? 0) + 1)
  const rows = [...counts.entries()].sort((a, b) => b[1] - a[1])
  const max = rows[0]![1]
  return (
    <ul className="space-y-2.5 px-5 py-4">
      {rows.map(([type, count]) => {
        const meta = eventMeta(type)
        return (
          <li key={type}>
            <div className="mb-1 flex justify-between text-xs">
              <span className="text-zinc-600">{meta.label}</span>
              <span className="font-medium text-zinc-900 tabular-nums">{count}</span>
            </div>
            <div className="h-1.5 rounded-full bg-zinc-100">
              <div className={`h-1.5 rounded-full ${TONE_BAR[meta.tone]}`} style={{ width: `${(count / max) * 100}%` }} />
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function RecentConversations({ conversations, names }: { conversations: Conversation[]; names: Map<number, string> }) {
  const recent = byLatest(conversations, (c) => c.last_message_at ?? c.created_at).slice(0, 5)
  if (!recent.length) return <EmptyState compact title="No conversations yet" />
  return <ConversationTable conversations={recent} customerNames={names} />
}

function RecentRecommendations({ recs, names }: { recs: Recommendation[]; names: Map<number, string> }) {
  if (!recs.length) {
    return <EmptyState compact icon={Sparkles} title="No pending recommendations" description="You're all caught up." />
  }
  return (
    <ul className="divide-y divide-zinc-100">
      {recs.map((rec) => (
        <li key={rec.id} className="px-5 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/insights" className="text-sm font-medium text-zinc-900 hover:underline">
              {rec.title}
            </Link>
            <PriorityBadge priority={rec.priority} />
          </div>
          <p className="mt-1 text-[11px] text-zinc-400">
            {recommendationTypeLabel(rec.recommendation_type)} ·{' '}
            <Link to={`/customers/${rec.customer_id}`} className="hover:text-zinc-700">
              {names.get(rec.customer_id) ?? `Customer #${rec.customer_id}`}
            </Link>{' '}
            · {formatRelative(rec.created_at)}
          </p>
        </li>
      ))}
    </ul>
  )
}
