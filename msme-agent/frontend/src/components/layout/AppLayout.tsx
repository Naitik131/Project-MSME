import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Menu } from 'lucide-react'
import { Sidebar } from './Sidebar'

export function AppLayout() {
  const [open, setOpen] = useState(false)

  return (
    <div className="min-h-full">
      <Sidebar open={open} onClose={() => setOpen(false)} />

      <div className="lg:pl-60">
        <div className="sticky top-0 z-20 flex h-12 items-center border-b border-zinc-200 bg-white/90 px-4 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} className="rounded p-1.5 text-zinc-600 hover:bg-zinc-100" aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <span className="ml-2 text-sm font-semibold">MSME Back Office</span>
        </div>

        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
