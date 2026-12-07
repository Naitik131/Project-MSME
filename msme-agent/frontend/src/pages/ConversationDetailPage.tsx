import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowRight, Cpu, FileText, MessageSquareText, Phone, UserRound, Zap } from 'lucide-react'
import { ApiError, api } from '../api/client'
import type { Message, ProcessingResult } from '../api/types'
import { Button } from '../components/ui/Controls'
import { ProcessingResultPanel } from '../components/ProcessingResultPanel'
import { processingErrorMessage } from '../lib/processing'
import { useAction } from '../hooks/useAction'
import { EventList } from '../components/EventList'
import { PageHeader } from '../components/layout/PageHeader'
import { Avatar } from '../components/ui/Avatar'
import { StatusBadge } from '../components/ui/Badge'
import { Card } from '../components/ui/Card'
import { RichText } from '../components/ui/RichText'
import { AsyncContent, EmptyState, ErrorState, LoadingRows } from '../components/ui/States'
import { useApi } from '../hooks/useApi'
import { formatDate, formatTime, humanize } from '../lib/format'
import { NotFoundPage } from './NotFoundPage'

export function ConversationDetailPage() {
  const id = Number(useParams().conversationId)
  const conversation = useApi((s) => api.conversation(id, s), [id])
  const messages = useApi((s) => api.conversationMessages(id, s), [id])
  const summary = useApi((s) => api.conversationSummary(id, s), [id])
  const events = useApi((s) => api.conversationEvents(id, s), [id])
  const [result, setResult] = useState<ProcessingResult>()
  const [refreshKey, setRefreshKey] = useState(0)

  // Runs the existing intelligence pipeline, then refreshes everything it may have changed.
  const process = useAction(async () => {
    setResult(undefined)
    const outcome = await api.processConversation(id)
    setResult(outcome)
    conversation.reload()
    messages.reload()
    summary.reload()
    events.reload()
    setRefreshKey((k) => k + 1)
  })

  if (!Number.isInteger(id)) return <NotFoundPage />
  if (conversation.error instanceof ApiError && conversation.error.status === 404) {
    return <NotFoundPage title="Conversation not found" backTo="/conversations" />
  }
  if (conversation.error) return <ErrorState error={conversation.error} onRetry={conversation.reload} />
  if (!conversation.data) return <LoadingRows rows={8} />

  const conv = conversation.data
  return (
    <>
      <PageHeader
        back={{ to: '/conversations', label: 'Conversations' }}
        title={`Conversation #${conv.id}`}
        description={
          <span className="inline-flex flex-wrap items-center gap-2">
            {humanize(conv.channel)} · started {formatDate(conv.created_at)} · {conv.message_count} messages
            <StatusBadge status={conv.status} />
          </span>
        }
        actions={
          <Button
            variant="primary"
            icon={<Cpu className="h-3.5 w-3.5" />}
            loading={process.pending}
            onClick={() => process.run()}
          >
            {process.pending ? 'Processing…' : 'Process conversation'}
          </Button>
        }
      />

      {(process.pending || result || process.error) && (
        <div className="mb-6">
          <ProcessingResultPanel
            pending={process.pending}
            result={result}
            error={process.error ? processingErrorMessage(process.error) : undefined}
            onDismiss={() => {
              setResult(undefined)
              process.clearError()
            }}
          />
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="self-start lg:col-span-2" title="Messages" bodyClassName="bg-zinc-50/60">
          <div className="max-h-[70vh] overflow-y-auto">
            <AsyncContent state={messages} rows={8}>
              {(data) =>
                data.length ? (
                  <MessageThread messages={data} />
                ) : (
                  <EmptyState icon={MessageSquareText} title="No messages in this conversation" />
                )
              }
            </AsyncContent>
          </div>
        </Card>

        <div className="space-y-6">
          <CustomerCard customerId={conv.customer_id} refreshKey={refreshKey} />

          <Card title="Conversation summary" description="Maintained by the intelligence pipeline">
            <AsyncContent state={summary}>
              {(data) =>
                data && data.summary.trim() ? (
                  <div className="px-5 py-4">
                    <RichText text={data.summary} className="text-sm leading-relaxed text-zinc-700" />
                    <p className="mt-3 text-[11px] text-zinc-400">
                      Covers {data.message_count} messages
                      {data.last_message_id != null && ` · through message #${data.last_message_id}`}
                    </p>
                  </div>
                ) : (
                  <EmptyState compact icon={FileText} title="No summary yet" description="A summary is created when this conversation is processed." />
                )
              }
            </AsyncContent>
          </Card>

          <Card title="Business events">
            <AsyncContent state={events}>
              {(data) =>
                data.length ? (
                  <EventList events={data} showConversationLink={false} />
                ) : (
                  <EmptyState compact icon={Zap} title="No events extracted" />
                )
              }
            </AsyncContent>
          </Card>
        </div>
      </div>
    </>
  )
}

function MessageThread({ messages }: { messages: Message[] }) {
  const { hash } = useLocation()

  // Scroll to a message referenced from an event, memory or timeline item.
  useEffect(() => {
    if (!hash) return
    document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'center' })
  }, [hash, messages])

  return (
    <div className="space-y-2 px-4 py-5 sm:px-6">
      {messages.map((m, index) => {
        const day = formatDate(m.created_at)
        const showDay = index === 0 || day !== formatDate(messages[index - 1]!.created_at)
        const outbound = m.direction === 'outbound'
        const highlighted = hash === `#message-${m.id}`
        return (
          <div key={m.id}>
            {showDay && (
              <div className="my-4 flex items-center gap-3 text-[11px] text-zinc-400">
                <span className="h-px flex-1 bg-zinc-200" />
                {day}
                <span className="h-px flex-1 bg-zinc-200" />
              </div>
            )}
            <div id={`message-${m.id}`} className={`flex ${outbound ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[80%] ${outbound ? 'items-end' : 'items-start'} flex flex-col`}>
                <div
                  className={`rounded-lg px-3.5 py-2 text-sm leading-relaxed whitespace-pre-wrap shadow-[0_1px_1px_rgba(0,0,0,0.03)] ${
                    outbound ? 'bg-zinc-900 text-zinc-50' : 'border border-zinc-200 bg-white text-zinc-800'
                  } ${highlighted ? 'ring-2 ring-amber-300 ring-offset-2 ring-offset-zinc-50' : ''}`}
                >
                  {m.content}
                </div>
                <span className="mt-1 px-1 text-[10px] text-zinc-400">
                  {outbound ? 'Business' : 'Customer'} · #{m.id}
                  {m.created_at && ` · ${formatTime(m.created_at)}`}
                </span>
              </div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function CustomerCard({ customerId, refreshKey }: { customerId: number | null; refreshKey: number }) {
  if (customerId == null) {
    return (
      <Card title="Customer">
        <EmptyState compact icon={UserRound} title="Not linked to a customer" description="Customer memory and events require a linked customer." />
      </Card>
    )
  }
  return <LinkedCustomer customerId={customerId} refreshKey={refreshKey} />
}

function LinkedCustomer({ customerId, refreshKey }: { customerId: number; refreshKey: number }) {
  const customer = useApi((s) => api.customer(customerId, s), [customerId, refreshKey])
  return (
    <Card title="Customer">
      <AsyncContent state={customer} rows={2}>
        {(c) => (
          <Link to={`/customers/${c.id}`} className="group flex items-center gap-3 px-5 py-4 hover:bg-zinc-50">
            <Avatar name={c.name} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-zinc-900">{c.name}</p>
              <p className="inline-flex items-center gap-1 text-xs text-zinc-500">
                <Phone className="h-3 w-3" /> {c.phone}
              </p>
              <p className="mt-0.5 text-[11px] text-zinc-400">
                {c.conversation_count} conversations · {c.active_memory_count} memories · {c.open_event_count} open events
              </p>
            </div>
            <ArrowRight className="h-4 w-4 text-zinc-300 group-hover:text-zinc-500" />
          </Link>
        )}
      </AsyncContent>
    </Card>
  )
}
