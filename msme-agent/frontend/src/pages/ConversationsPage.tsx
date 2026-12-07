import { useMemo, useState } from 'react'
import { MessagesSquare } from 'lucide-react'
import { api } from '../api/client'
import { ConversationTable } from '../components/ConversationTable'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { useApi } from '../hooks/useApi'
import { useCustomers } from '../hooks/useCustomerNames'
import { humanize, parseDate } from '../lib/format'

export function ConversationsPage() {
  const conversations = useApi((s) => api.conversations(s), [])
  const { names } = useCustomers()
  const [channel, setChannel] = useState('all')

  const channels = useMemo(
    () => [...new Set((conversations.data ?? []).map((c) => c.channel))].sort(),
    [conversations.data],
  )

  return (
    <>
      <PageHeader title="Conversations" description="Customer conversations across channels, most recently active first." />

      <Card
        title={conversations.data ? `${conversations.data.length} conversations` : 'Conversations'}
        action={
          channels.length > 1 && (
            <select
              value={channel}
              onChange={(e) => setChannel(e.target.value)}
              className="rounded-md border border-zinc-200 bg-white px-2.5 py-1.5 text-sm text-zinc-700 focus:border-zinc-400 focus:outline-none"
            >
              <option value="all">All channels</option>
              {channels.map((ch) => (
                <option key={ch} value={ch}>
                  {humanize(ch)}
                </option>
              ))}
            </select>
          )
        }
      >
        <AsyncContent state={conversations} rows={6}>
          {(data) => {
            const rows = data
              .filter((c) => channel === 'all' || c.channel === channel)
              .sort(
                (a, b) =>
                  (parseDate(b.last_message_at ?? b.created_at)?.getTime() ?? 0) -
                  (parseDate(a.last_message_at ?? a.created_at)?.getTime() ?? 0),
              )
            return rows.length ? (
              <ConversationTable conversations={rows} customerNames={names} />
            ) : (
              <EmptyState icon={MessagesSquare} title="No conversations yet" />
            )
          }}
        </AsyncContent>
      </Card>
    </>
  )
}
