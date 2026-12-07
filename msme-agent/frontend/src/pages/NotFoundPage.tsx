import { Link } from 'react-router-dom'
import { SearchX } from 'lucide-react'
import { EmptyState } from '../components/ui/States'

export function NotFoundPage({ title = 'Page not found', backTo = '/' }: { title?: string; backTo?: string }) {
  return (
    <div className="rounded-lg border border-zinc-200 bg-white">
      <EmptyState
        icon={SearchX}
        title={title}
        description={
          <Link to={backTo} className="font-medium text-zinc-700 underline underline-offset-2 hover:text-zinc-900">
            Go back
          </Link>
        }
      />
    </div>
  )
}
