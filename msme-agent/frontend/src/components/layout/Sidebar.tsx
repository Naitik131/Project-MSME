import { NavLink } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import {
  ClipboardList,
  FileStack,
  House,
  LayoutDashboard,
  MessagesSquare,
  Plug,
  Sparkles,
  Users,
  X,
} from 'lucide-react'

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  soon?: boolean
}

const NAV: NavItem[] = [
  { to: '/', label: 'Home', icon: House },
  { to: '/analysis', label: 'Analysis', icon: LayoutDashboard },
  { to: '/customers', label: 'Customers', icon: Users },
  { to: '/conversations', label: 'Conversations', icon: MessagesSquare },
  { to: '/tasks', label: 'Tasks & Follow-ups', icon: ClipboardList },
  { to: '/insights', label: 'AI Insights', icon: Sparkles },
  { to: '/integrations', label: 'Integrations', icon: Plug },
  { to: '/records', label: 'Business Records', icon: FileStack, soon: true },
]

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <>
      {open && (
        <div className="fixed inset-0 z-30 bg-zinc-900/20 lg:hidden" onClick={onClose} aria-hidden="true" />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-zinc-200 bg-white transition-transform lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-zinc-100 px-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-zinc-900 text-[11px] font-semibold text-white">
              MB
            </div>
            <div className="leading-tight">
              <p className="text-sm font-semibold text-zinc-900">MSME Back Office</p>
              <p className="text-[11px] text-zinc-400">Business operations</p>
            </div>
          </div>
          <button onClick={onClose} className="rounded p-1 text-zinc-400 hover:bg-zinc-100 lg:hidden" aria-label="Close menu">
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 px-2 py-3">
          {NAV.map((item, index) => (
            <div key={item.to}>
              {item.soon && !NAV[index - 1]?.soon && (
                <p className="px-2.5 pt-4 pb-1.5 text-[10px] font-semibold tracking-wider text-zinc-400 uppercase">
                  Coming soon
                </p>
              )}
              <NavLink
                to={item.to}
                end={item.to === '/'}
                onClick={onClose}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm transition-colors ${
                    isActive
                      ? 'bg-zinc-100 font-medium text-zinc-900'
                      : 'text-zinc-600 hover:bg-zinc-50 hover:text-zinc-900'
                  }`
                }
              >
                <item.icon className="h-4 w-4 shrink-0" strokeWidth={1.75} />
                <span className="truncate">{item.label}</span>
              </NavLink>
            </div>
          ))}
        </nav>

        <div className="border-t border-zinc-100 px-4 py-3 text-[11px] text-zinc-400">
          Owner-controlled · no automatic actions
        </div>
      </aside>
    </>
  )
}
