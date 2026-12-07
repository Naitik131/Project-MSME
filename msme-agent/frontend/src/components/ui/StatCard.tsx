import type { LucideIcon } from 'lucide-react'
import { Skeleton } from './States'

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  loading,
}: {
  label: string
  value: string | number | null
  hint?: string
  icon: LucideIcon
  loading?: boolean
}) {
  return (
    <div className="rounded-lg border border-zinc-200 bg-white px-5 py-4 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
      <div className="flex items-center justify-between">
        <p className="text-xs font-medium text-zinc-500">{label}</p>
        <Icon className="h-4 w-4 text-zinc-400" strokeWidth={1.75} />
      </div>
      {loading ? (
        <Skeleton className="mt-3 h-7 w-16" />
      ) : (
        <p className="mt-2 text-2xl font-semibold tracking-tight text-zinc-900 tabular-nums">
          {value ?? <span className="text-base font-normal text-zinc-400">Unavailable</span>}
        </p>
      )}
      {hint && <p className="mt-1 text-[11px] text-zinc-400">{hint}</p>}
    </div>
  )
}
