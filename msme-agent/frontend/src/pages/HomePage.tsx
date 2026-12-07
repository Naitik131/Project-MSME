import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, BellRing, CheckCircle2, CircleCheckBig, ListChecks, PlayCircle, RefreshCw } from 'lucide-react'
import { api } from '../api/client'
import type { Action } from '../api/types'
import { ActionCard } from '../components/ActionCard'
import { PageHeader } from '../components/layout/PageHeader'
import { Card } from '../components/ui/Card'
import { Button } from '../components/ui/Controls'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { useApi } from '../hooks/useApi'
import { useCustomers } from '../hooks/useCustomerNames'

export function HomePage() {
  const centre = useApi((s) => api.commandCentre(s), [])
  const { names } = useCustomers()

  const section = (title: string, description: string, items: Action[], icon: ReactNode) =>
    items.length > 0 && (
      <Card
        title={
          <span className="flex items-center gap-2">
            {icon}
            {title}
            <span className="rounded bg-zinc-100 px-1.5 text-xs font-medium text-zinc-600 tabular-nums">{items.length}</span>
          </span>
        }
        description={description}
        bodyClassName="divide-y divide-zinc-100"
      >
        {items.map((a) => (
          <ActionCard
            key={a.id}
            action={a}
            customerName={a.customer_id ? names.get(a.customer_id) : undefined}
            onChanged={centre.reload}
          />
        ))}
      </Card>
    )

  return (
    <>
      <PageHeader
        title="Home"
        description="What needs your attention now. Nothing is sent to a customer without your approval unless you have made that action autonomous."
        actions={
          <Button icon={<RefreshCw className="h-3.5 w-3.5" />} loading={centre.loading && !!centre.data} onClick={centre.reload}>
            Refresh
          </Button>
        }
      />

      <AsyncContent state={centre} rows={5}>
        {(data) => {
          const needsIntervention = [...data.failed, ...data.executing]
          const empty =
            !data.alerts.length &&
            !data.awaiting_approval.length &&
            !data.ready_to_execute.length &&
            !needsIntervention.length
          return (
            <div className="space-y-5">
              {data.alerts.length > 0 && (
                <Card
                  title={
                    <span className="flex items-center gap-2">
                      <BellRing className="h-4 w-4 text-rose-600" />
                      Alerts
                    </span>
                  }
                  bodyClassName="divide-y divide-zinc-100"
                >
                  {data.alerts.map((alert, i) => (
                    <div key={i} className="flex items-start gap-3 px-5 py-3">
                      <AlertTriangle
                        className={`mt-0.5 h-4 w-4 shrink-0 ${alert.severity === 'high' ? 'text-rose-600' : 'text-amber-500'}`}
                      />
                      <div className="min-w-0 flex-1 text-sm">
                        <p className="font-medium text-zinc-900">{alert.title}</p>
                        {alert.detail && <p className="mt-0.5 text-xs text-zinc-500">{alert.detail}</p>}
                      </div>
                      {alert.link && (
                        <Link to={alert.link} className="shrink-0 text-xs font-medium text-zinc-700 hover:underline">
                          Review
                        </Link>
                      )}
                    </div>
                  ))}
                </Card>
              )}

              {empty && (
                <Card>
                  <EmptyState
                    icon={CircleCheckBig}
                    title="All clear"
                    description="No actions are waiting for you. New proposals appear here after conversations are processed."
                  />
                </Card>
              )}

              {section(
                'Awaiting your approval',
                'Proposed by the agent. Review the suggested content before it goes out.',
                data.awaiting_approval,
                <ListChecks className="h-4 w-4 text-amber-600" />,
              )}
              {section(
                'Ready to execute',
                'Approved, or allowed to run without approval. Permissions are re-checked when you execute.',
                data.ready_to_execute,
                <PlayCircle className="h-4 w-4 text-teal-600" />,
              )}
              {section(
                'Needs intervention',
                'Failed, or still marked as executing. Failed actions never count as done.',
                needsIntervention,
                <AlertTriangle className="h-4 w-4 text-rose-600" />,
              )}
              {section(
                'Recently completed by the agent',
                'Autonomous actions, run without approval and verified.',
                data.recent_autonomous,
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />,
              )}
            </div>
          )
        }}
      </AsyncContent>
    </>
  )
}
