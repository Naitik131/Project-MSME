import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronRight, Search, Users } from 'lucide-react'
import { PageHeader } from '../components/layout/PageHeader'
import { Avatar } from '../components/ui/Avatar'
import { Card } from '../components/ui/Card'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { useCustomers } from '../hooks/useCustomerNames'
import { formatRelative, parseDate } from '../lib/format'
import type { Customer } from '../api/types'

export function CustomersPage() {
  const customers = useCustomers()
  const [query, setQuery] = useState('')

  return (
    <>
      <PageHeader title="Customers" description="Everyone your business is in conversation with." />

      <Card
        title={customers.data ? `${customers.data.length} customer${customers.data.length === 1 ? '' : 's'}` : 'Customers'}
        action={
          <label className="relative block">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-zinc-400" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search name or phone"
              className="w-44 rounded-md border sm:w-56 border-zinc-200 bg-white py-1.5 pr-3 pl-8 text-sm placeholder:text-zinc-400 focus:border-zinc-400 focus:ring-2 focus:ring-zinc-100 focus:outline-none"
            />
          </label>
        }
      >
        <AsyncContent state={customers} rows={6}>
          {(data) => <CustomerTable customers={data} query={query} />}
        </AsyncContent>
      </Card>
    </>
  )
}

function CustomerTable({ customers, query }: { customers: Customer[]; query: string }) {
  const navigate = useNavigate()

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    const digits = q.replace(/\D/g, '')
    const filtered = q
      ? customers.filter(
          (c) => c.name.toLowerCase().includes(q) || (digits && c.phone.replace(/\D/g, '').includes(digits)),
        )
      : customers
    return [...filtered].sort(
      (a, b) => (parseDate(b.last_activity_at)?.getTime() ?? 0) - (parseDate(a.last_activity_at)?.getTime() ?? 0),
    )
  }, [customers, query])

  if (!customers.length) {
    return <EmptyState icon={Users} title="No customers yet" description="Customers added in the backend will appear here." />
  }
  if (!rows.length) {
    return <EmptyState icon={Search} title="No matching customers" description={`Nothing matches “${query}”.`} />
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-zinc-100 text-[11px] tracking-wide text-zinc-400 uppercase">
            <th className="px-5 py-2.5 font-medium">Customer</th>
            <th className="px-3 py-2.5 font-medium">Phone</th>
            <th className="px-3 py-2.5 text-right font-medium">Conversations</th>
            <th className="px-3 py-2.5 text-right font-medium">Open events</th>
            <th className="px-3 py-2.5 text-right font-medium">Memories</th>
            <th className="px-3 py-2.5 font-medium">Last activity</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {rows.map((c) => (
            <tr key={c.id} onClick={() => navigate(`/customers/${c.id}`)} className="cursor-pointer hover:bg-zinc-50">
              <td className="px-5 py-3">
                <div className="flex items-center gap-3">
                  <Avatar name={c.name} size="sm" />
                  <div className="min-w-0">
                    <p className="truncate font-medium text-zinc-900">{c.name}</p>
                    {c.email && <p className="truncate text-[11px] text-zinc-400">{c.email}</p>}
                  </div>
                </div>
              </td>
              <td className="px-3 py-3 whitespace-nowrap text-zinc-600 tabular-nums">{c.phone}</td>
              <td className="px-3 py-3 text-right text-zinc-600 tabular-nums">{c.conversation_count}</td>
              <td className="px-3 py-3 text-right text-zinc-600 tabular-nums">{c.open_event_count}</td>
              <td className="px-3 py-3 text-right text-zinc-600 tabular-nums">{c.active_memory_count}</td>
              <td className="px-3 py-3 whitespace-nowrap text-zinc-500">
                {c.last_activity_at ? formatRelative(c.last_activity_at) : <span className="text-zinc-300">No activity</span>}
              </td>
              <td className="pr-4 text-zinc-300">
                <ChevronRight className="h-4 w-4" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
