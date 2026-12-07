import { useCallback, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Eye, PenLine, Plug, PlugZap, RefreshCw, Unplug } from 'lucide-react'
import { api } from '../api/client'
import type { AutonomyMode, Integration, IntegrationPermission } from '../api/types'
import { PageHeader } from '../components/layout/PageHeader'
import { Badge } from '../components/ui/Badge'
import { Card } from '../components/ui/Card'
import { Button, Dialog, InlineError, Select } from '../components/ui/Controls'
import { StatCard } from '../components/ui/StatCard'
import { AsyncContent, EmptyState } from '../components/ui/States'
import { useAction } from '../hooks/useAction'
import { useApi } from '../hooks/useApi'
import { formatDateTime, formatRelative } from '../lib/format'
import type { Tone } from '../lib/eventStyles'
import { AUTONOMY_LABELS, actionLabel } from '../lib/actionStyles'

const STATUS_META: Record<Integration['status'], { label: string; tone: Tone }> = {
  connected: { label: 'Connected', tone: 'green' },
  not_connected: { label: 'Not connected', tone: 'neutral' },
  disconnected: { label: 'Disconnected', tone: 'neutral' },
  error: { label: 'Error', tone: 'red' },
}

const PERMISSION_META: Record<IntegrationPermission, { label: string; hint: string }> = {
  read: { label: 'Read', hint: 'Fetch data and run syncs' },
  write: { label: 'Write', hint: 'Create records — every write still needs your approval' },
}

export function IntegrationsPage() {
  const list = useApi((s) => api.integrations(s), [])
  const items = list.data ?? []
  const loading = !list.data && list.loading

  return (
    <>
      <PageHeader
        title="Integrations"
        description="Connect external systems. Credentials stay on the server, and write actions always require your approval."
      />

      <div className="mb-6 grid grid-cols-3 gap-3">
        <StatCard label="Available" value={list.data ? items.length : null} icon={Plug} loading={loading} />
        <StatCard
          label="Connected"
          value={list.data ? items.filter((i) => i.status === 'connected').length : null}
          icon={PlugZap}
          loading={loading}
        />
        <StatCard
          label="Needs attention"
          value={list.data ? items.filter((i) => i.status === 'error' || i.last_sync_status === 'failed').length : null}
          icon={AlertTriangle}
          loading={loading}
        />
      </div>

      <AsyncContent state={list} rows={3}>
        {(data) =>
          data.length === 0 ? (
            <Card>
              <EmptyState icon={Plug} title="No integrations available" />
            </Card>
          ) : (
            <div className="space-y-4">
              {data.map((integration) => (
                <IntegrationCard key={integration.provider} integration={integration} onChanged={list.reload} />
              ))}
            </div>
          )
        }
      </AsyncContent>

      <AutonomyCard />
    </>
  )
}

function AutonomyCard() {
  const policies = useApi((s) => api.actionPolicies(s), [])
  const { reload } = policies
  const save = useAction(
    useCallback(
      async (name: string, mode: AutonomyMode) => {
        await api.setActionPolicy(name, mode)
        reload()
      },
      [reload],
    ),
  )
  return (
    <Card
      className="mt-6"
      title="Agent autonomy"
      description="What the AI agent may do on its own. Enforced on the server; integration permissions still apply. Your own actions are not affected."
    >
      <AsyncContent state={policies} rows={3}>
        {(data) => (
          <ul className="divide-y divide-zinc-100">
            {data.map((p) => (
              <li key={p.action_name} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0 text-sm">
                  <p className="flex items-center gap-2 font-medium text-zinc-900">
                    {actionLabel(p.action_name)}
                    <Badge tone={p.permission === 'write' ? 'amber' : 'blue'}>{p.permission}</Badge>
                    {!p.is_default && <Badge tone="violet">Customised</Badge>}
                  </p>
                  <p className="text-[11px] text-zinc-500">
                    <code>{p.action_name}</code> · {p.description}
                  </p>
                </div>
                <Select
                  label={`Autonomy for ${p.action_name}`}
                  value={p.mode}
                  onChange={(mode) => save.run(p.action_name, mode as AutonomyMode)}
                  options={p.allowed_modes.map((m) => ({ value: m, label: AUTONOMY_LABELS[m] ?? m }))}
                />
              </li>
            ))}
          </ul>
        )}
      </AsyncContent>
      {save.error && (
        <div className="px-5 pb-4">
          <InlineError error={save.error} />
        </div>
      )}
    </Card>
  )
}

function IntegrationCard({ integration: initial, onChanged }: { integration: Integration; onChanged: () => void }) {
  const [integration, setIntegration] = useState(initial)
  const [selected, setSelected] = useState<IntegrationPermission[]>(['read'])
  const [confirmDisconnect, setConfirmDisconnect] = useState(false)
  const [pendingOp, setPendingOp] = useState<string>()

  // Keep in sync when the parent list reloads.
  const [seen, setSeen] = useState(initial)
  if (seen !== initial) {
    setSeen(initial)
    setIntegration(initial)
  }

  const action = useAction(
    useCallback(
      async (op: string, call: () => Promise<Integration>) => {
        setPendingOp(op)
        try {
          const updated = await call()
          setIntegration(updated)
          onChanged()
          return updated
        } finally {
          setPendingOp(undefined)
        }
      },
      [onChanged],
    ),
  )

  const { provider } = integration
  const connected = integration.status === 'connected'
  const status = STATUS_META[integration.status] ?? { label: integration.status, tone: 'neutral' as Tone }
  const granted = connected ? integration.permissions : selected
  const canSync = connected && integration.supports_sync && integration.permissions.includes('read')

  const togglePermission = (perm: IntegrationPermission) => {
    const next = granted.includes(perm) ? granted.filter((p) => p !== perm) : [...granted, perm]
    if (connected) action.run('permissions', () => api.updateIntegrationPermissions(provider, next))
    else setSelected(next)
  }

  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          {integration.display_name}
          <Badge tone={status.tone}>{status.label}</Badge>
          {integration.has_credentials && <Badge tone="teal">Credentials stored</Badge>}
        </span>
      }
      description={integration.description}
      action={
        <div className="flex gap-2">
          {canSync && (
            <Button
              size="sm"
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              loading={pendingOp === 'sync'}
              disabled={!!pendingOp}
              onClick={() => action.run('sync', () => api.syncIntegration(provider))}
            >
              Sync now
            </Button>
          )}
          {connected ? (
            <Button
              size="sm"
              variant="danger"
              icon={<Unplug className="h-3.5 w-3.5" />}
              disabled={!!pendingOp}
              onClick={() => setConfirmDisconnect(true)}
            >
              Disconnect
            </Button>
          ) : (
            <Button
              size="sm"
              variant="primary"
              icon={<PlugZap className="h-3.5 w-3.5" />}
              loading={pendingOp === 'connect'}
              disabled={!!pendingOp || integration.requires_credentials}
              title={integration.requires_credentials ? 'Credential entry is not available in this release' : undefined}
              onClick={() => action.run('connect', () => api.connectIntegration(provider, selected))}
            >
              {integration.status === 'not_connected' ? 'Connect' : 'Reconnect'}
            </Button>
          )}
        </div>
      }
    >
      <div className="grid gap-5 px-5 py-4 md:grid-cols-3">
        <section>
          <h3 className="mb-2 text-xs font-medium text-zinc-500">Permissions</h3>
          <div className="space-y-2">
            {integration.available_permissions.map((perm) => (
              <label key={perm} className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 accent-zinc-900"
                  checked={granted.includes(perm)}
                  disabled={!!pendingOp}
                  onChange={() => togglePermission(perm)}
                />
                <span>
                  <span className="font-medium text-zinc-800">{PERMISSION_META[perm]?.label ?? perm}</span>
                  <span className="block text-[11px] text-zinc-500">{PERMISSION_META[perm]?.hint}</span>
                </span>
              </label>
            ))}
          </div>
          {!connected && <p className="mt-2 text-[11px] text-zinc-400">Applied when you connect.</p>}
        </section>

        <section>
          <h3 className="mb-2 text-xs font-medium text-zinc-500">Capabilities</h3>
          <ul className="space-y-1.5">
            {integration.operations.map((op) => {
              const allowed = connected && integration.permissions.includes(op.kind)
              return (
                <li key={op.name} className="flex items-start gap-2 text-sm">
                  {op.kind === 'read' ? (
                    <Eye className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" />
                  ) : (
                    <PenLine className="mt-0.5 h-3.5 w-3.5 shrink-0 text-zinc-400" />
                  )}
                  <span className="min-w-0">
                    <span className="flex items-center gap-1.5">
                      <code className="text-xs text-zinc-800">{op.name}</code>
                      <Badge tone={op.kind === 'write' ? 'amber' : 'blue'}>{op.kind}</Badge>
                      {allowed && <CheckCircle2 className="h-3 w-3 text-emerald-600" aria-label="Allowed" />}
                    </span>
                    <span className="block text-[11px] text-zinc-500">{op.description}</span>
                  </span>
                </li>
              )
            })}
          </ul>
        </section>

        <section>
          <h3 className="mb-2 text-xs font-medium text-zinc-500">Activity</h3>
          <dl className="space-y-1 text-sm">
            <Row label="Connected">{integration.connected_at ? formatDateTime(integration.connected_at) : '—'}</Row>
            <Row label="Last sync">
              {integration.last_sync_at ? formatRelative(integration.last_sync_at) : integration.supports_sync ? 'Never' : 'Not supported'}
            </Row>
            {integration.last_sync_status && (
              <Row label="Sync status">
                <Badge tone={integration.last_sync_status === 'success' ? 'green' : 'red'}>{integration.last_sync_status}</Badge>
              </Row>
            )}
          </dl>
          {integration.last_error && (
            <p className="mt-2 flex items-start gap-1.5 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs text-rose-700">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {integration.last_error}
            </p>
          )}
          {integration.recent_syncs.length > 0 && (
            <ul className="mt-3 space-y-1 border-t border-zinc-100 pt-2 text-[11px] text-zinc-500">
              {integration.recent_syncs.map((run) => (
                <li key={run.id} className="flex justify-between gap-2">
                  <span>{formatDateTime(run.finished_at ?? run.started_at)}</span>
                  <span className={run.status === 'failed' ? 'text-rose-600' : ''}>
                    {run.status === 'success' ? `${run.records_synced} records` : run.status}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {action.error && (
        <div className="px-5 pb-4">
          <InlineError error={action.error} />
        </div>
      )}

      <Dialog
        open={confirmDisconnect}
        title={`Disconnect ${integration.display_name}?`}
        description="Stored credentials are deleted. Pending actions for this integration will be blocked until you reconnect."
        onClose={() => setConfirmDisconnect(false)}
        footer={
          <>
            <Button onClick={() => setConfirmDisconnect(false)}>Cancel</Button>
            <Button
              variant="danger"
              loading={pendingOp === 'disconnect'}
              onClick={async () => {
                await action.run('disconnect', () => api.disconnectIntegration(provider))
                setConfirmDisconnect(false)
              }}
            >
              Disconnect
            </Button>
          </>
        }
      >
        <p className="text-sm text-zinc-600">Sync history and the audit log are kept.</p>
      </Dialog>
    </Card>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-zinc-500">{label}</dt>
      <dd className="text-right text-zinc-800">{children}</dd>
    </div>
  )
}
