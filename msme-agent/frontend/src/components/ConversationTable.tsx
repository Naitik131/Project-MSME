import { useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import type { Conversation } from '../api/types'
import { formatDate, formatRelative, humanize } from '../lib/format'
import { StatusBadge } from './ui/Badge'

export function ConversationTable({
  conversations,
  customerNames,
  showCustomer = true,
}: {
  conversations: Conversation[]
  customerNames?: Map<number, string>
  showCustomer?: boolean
}) {
  const navigate = useNavigate()

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-zinc-100 text-[11px] font-medium tracking-wide text-zinc-400 uppercase">
            <th className="px-5 py-2.5 font-medium">Conversation</th>
            {showCustomer && <th className="px-3 py-2.5 font-medium">Customer</th>}
            <th className="px-3 py-2.5 font-medium">Channel</th>
            <th className="px-3 py-2.5 font-medium">Status</th>
            <th className="px-3 py-2.5 text-right font-medium">Messages</th>
            <th className="px-3 py-2.5 font-medium">Created</th>
            <th className="px-3 py-2.5 font-medium">Last activity</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {conversations.map((c) => {
            const name = c.customer_id != null ? customerNames?.get(c.customer_id) : undefined
            return (
              <tr
                key={c.id}
                onClick={() => navigate(`/conversations/${c.id}`)}
                className="cursor-pointer hover:bg-zinc-50"
              >
                <td className="px-5 py-3 font-medium text-zinc-900">#{c.id}</td>
                {showCustomer && (
                  <td className="px-3 py-3 text-zinc-700">
                    {name ?? <span className="text-zinc-400">{c.customer_id != null ? `Customer #${c.customer_id}` : 'Unlinked'}</span>}
                  </td>
                )}
                <td className="px-3 py-3 text-zinc-600">{humanize(c.channel)}</td>
                <td className="px-3 py-3">
                  <StatusBadge status={c.status} />
                </td>
                <td className="px-3 py-3 text-right text-zinc-600 tabular-nums">{c.message_count}</td>
                <td className="px-3 py-3 whitespace-nowrap text-zinc-500">{formatDate(c.created_at)}</td>
                <td className="px-3 py-3 whitespace-nowrap text-zinc-500">
                  {c.last_message_at ? formatRelative(c.last_message_at) : <span className="text-zinc-300">No messages</span>}
                </td>
                <td className="pr-4 text-zinc-300">
                  <ChevronRight className="h-4 w-4" />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
