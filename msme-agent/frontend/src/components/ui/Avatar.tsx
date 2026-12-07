import { initials } from '../../lib/format'

export function Avatar({ name, size = 'md' }: { name: string; size?: 'sm' | 'md' | 'lg' }) {
  const sizes = { sm: 'h-7 w-7 text-[11px]', md: 'h-8 w-8 text-xs', lg: 'h-11 w-11 text-sm' }
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full bg-zinc-100 font-medium text-zinc-600 ring-1 ring-zinc-200 ${sizes[size]}`}
    >
      {initials(name) || '?'}
    </span>
  )
}
