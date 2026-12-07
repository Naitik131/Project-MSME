import type { LucideIcon } from 'lucide-react'
import { PageHeader } from '../components/layout/PageHeader'

export function PlaceholderPage({
  title,
  description,
  icon: Icon,
  plannedItems,
}: {
  title: string
  description: string
  icon: LucideIcon
  plannedItems: string[]
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <div className="rounded-lg border border-dashed border-zinc-300 bg-white px-6 py-14">
        <div className="mx-auto max-w-md text-center">
          <div className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50">
            <Icon className="h-5 w-5 text-zinc-400" strokeWidth={1.75} />
          </div>
          <p className="text-sm font-semibold text-zinc-900">Not available yet</p>
          <p className="mt-1 text-sm text-zinc-500">
            This section is planned. No data is shown here until the backend supports it.
          </p>
          <ul className="mt-6 space-y-2 text-left">
            {plannedItems.map((item) => (
              <li key={item} className="flex items-start gap-2.5 rounded-md border border-zinc-100 bg-zinc-50/60 px-3 py-2 text-sm text-zinc-600">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-zinc-300" />
                {item}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </>
  )
}
