import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Info, RefreshCw, Sparkles } from 'lucide-react'
import { api } from '../api/client'
import { RecommendationCard } from '../components/RecommendationCard'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { Button, InlineError, Select } from '../components/ui/Controls'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { Tabs } from '../components/ui/Tabs'
import { useAction } from '../hooks/useAction'
import { useApi } from '../hooks/useApi'
import { useCustomers } from '../hooks/useCustomerNames'
import { RECOMMENDATION_TYPE_LABELS } from '../lib/workflowStyles'

const STATUS_TABS = [
  { value: 'pending', label: 'Pending' },
  { value: 'deferred', label: 'Deferred' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'all', label: 'All' },
]

export function InsightsPage() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? 'pending'
  const type = params.get('type') ?? 'all'
  const { names } = useCustomers()
  const [notice, setNotice] = useState<string>()

  const setFilter = (key: string, value: string, fallback: string) => {
    const next = new URLSearchParams(params)
    if (value === fallback) next.delete(key)
    else next.set(key, value)
    setParams(next, { replace: true })
  }

  const list = useApi(
    (s) =>
      api.recommendations(
        {
          status: status === 'all' ? undefined : status,
          recommendation_type: type === 'all' ? undefined : type,
        },
        s,
      ),
    [status, type],
  )
  const summary = useApi((s) => api.workflowSummary(s), [list.data])

  const generate = useAction(async () => {
    const result = await api.generateRecommendations()
    const n = result.created.length
    setNotice(n ? `${n} new recommendation${n === 1 ? '' : 's'} added.` : 'No new recommendations. Everything is up to date.')
    list.reload()
  })

  return (
    <>
      <PageHeader
        title="AI Insights"
        description="Recommendations based on recorded business events and customer commitments. You decide what happens next."
        actions={
          <Button icon={<RefreshCw className="h-3.5 w-3.5" />} loading={generate.pending} onClick={() => generate.run()}>
            Check for new recommendations
          </Button>
        }
      />

      <div className="mb-4 flex items-start gap-2 rounded-lg border border-zinc-200 bg-white px-4 py-3 text-xs leading-relaxed text-zinc-600">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" />
        <p>
          Recommendations come from fixed business rules applied to your recorded events and customer memory. Each
          one separates <span className="font-medium text-zinc-800">recorded facts</span> from the{' '}
          <span className="font-medium text-zinc-800">inference</span> behind it. Approving only creates an internal
          follow-up task — nothing is sent to customers and no orders or payments are changed.
        </p>
      </div>

      {notice && <p className="mb-4 text-xs text-zinc-500">{notice}</p>}
      <div className="mb-4 empty:hidden">
        <InlineError error={generate.error} />
      </div>

      <Card
        title={
          <Tabs
            tabs={STATUS_TABS.map((t) => ({
              ...t,
              count:
                t.value === 'pending'
                  ? summary.data?.pending_recommendations
                  : t.value === 'deferred'
                    ? summary.data?.deferred_recommendations
                    : undefined,
            }))}
            value={status}
            onChange={(v) => setFilter('status', v, 'pending')}
          />
        }
        action={
          <Select
            label="Recommendation type"
            value={type}
            onChange={(v) => setFilter('type', v, 'all')}
            options={[
              { value: 'all', label: 'All types' },
              ...Object.entries(RECOMMENDATION_TYPE_LABELS).map(([value, label]) => ({ value, label })),
            ]}
          />
        }
      >
        <AsyncContent state={list} rows={6}>
          {(recs) =>
            recs.length ? (
              <div className="divide-y divide-zinc-100">
                {recs.map((rec) => (
                  <RecommendationCard
                    key={rec.id}
                    recommendation={rec}
                    customerName={names.get(rec.customer_id)}
                    onChanged={list.reload}
                  />
                ))}
              </div>
            ) : (
              <EmptyState
                icon={Sparkles}
                title={status === 'pending' ? 'No pending recommendations' : 'Nothing here'}
                description={
                  status === 'pending'
                    ? 'New recommendations appear after conversations are processed, or when you check for new ones.'
                    : 'No recommendations match these filters.'
                }
              />
            )
          }
        </AsyncContent>
      </Card>
    </>
  )
}
