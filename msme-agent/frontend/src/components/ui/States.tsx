import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { AlertTriangle, Inbox, RotateCw } from 'lucide-react'
import { ApiError } from '../../api/client'

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-zinc-100 ${className}`} />
}

export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-4" />
      ))}
    </div>
  )
}

export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  compact = false,
}: {
  icon?: LucideIcon
  title: string
  description?: ReactNode
  compact?: boolean
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? 'px-5 py-8' : 'px-6 py-14'}`}>
      <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50">
        <Icon className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
      </div>
      <p className="text-sm font-medium text-zinc-800">{title}</p>
      {description && <p className="mt-1 max-w-sm text-xs leading-relaxed text-zinc-500">{description}</p>}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const offline = error instanceof ApiError && error.status === 0
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-md border border-rose-200 bg-rose-50">
        <AlertTriangle className="h-4 w-4 text-rose-500" strokeWidth={1.75} />
      </div>
      <p className="text-sm font-medium text-zinc-800">
        {offline ? 'Backend unavailable' : 'Could not load data'}
      </p>
      <p className="mt-1 max-w-sm text-xs leading-relaxed text-zinc-500">{error.message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md border border-zinc-200 bg-white px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
        >
          <RotateCw className="h-3.5 w-3.5" /> Retry
        </button>
      )}
    </div>
  )
}

/** Renders loading / error / children for a data section. */
export function AsyncContent<T>({
  state,
  rows,
  children,
}: {
  state: { data: T | undefined; error: Error | undefined; loading: boolean; reload: () => void }
  rows?: number
  children: (data: T) => ReactNode
}) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />
  if (state.loading && state.data === undefined) return <LoadingRows rows={rows} />
  if (state.data === undefined) return null
  return <>{children(state.data)}</>
}
