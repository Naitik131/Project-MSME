import type { BusinessEventDetails } from '../api/types'

/** Backend SQLite timestamps are UTC but may be sent without an offset. */
export function parseDate(value: string | null | undefined): Date | null {
  if (!value) return null
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(value)
  const date = new Date(hasZone ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

const dateFmt = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })

export function formatDate(value: string | null | undefined): string {
  const d = parseDate(value)
  return d ? dateFmt.format(d) : '—'
}

export function formatDateTime(value: string | null | undefined): string {
  const d = parseDate(value)
  return d ? dateTimeFmt.format(d) : '—'
}

export function formatTime(value: string | null | undefined): string {
  const d = parseDate(value)
  return d ? timeFmt.format(d) : ''
}

export function formatRelative(value: string | null | undefined): string {
  const d = parseDate(value)
  if (!d) return '—'
  const seconds = Math.round((Date.now() - d.getTime()) / 1000)
  if (seconds < 60) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days}d ago`
  return dateFmt.format(d)
}

export function humanize(value: string): string {
  const text = value.replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('')
}

/** Display list of the structured fields the backend extracted. */
export function eventDetailItems(details: BusinessEventDetails): { label: string; value: string }[] {
  const items: { label: string; value: string }[] = []
  if (details.product) items.push({ label: 'Product', value: details.product })
  if (details.quantity != null)
    items.push({ label: 'Quantity', value: `${details.quantity}${details.unit ? ` ${details.unit}` : ''}` })
  if (details.amount != null)
    items.push({
      label: 'Amount',
      value: `${details.currency ? `${details.currency} ` : ''}${details.amount.toLocaleString()}`,
    })
  if (details.date) items.push({ label: 'Date', value: details.date })
  if (details.notes) items.push({ label: 'Notes', value: details.notes })
  return items
}

/** Plain-text version of AI-written markdown for compact previews. */
export function stripMarkdown(text: string): string {
  return text.replace(/\*\*([^*]+)\*\*/g, '$1').replace(/^\s*[*-]\s+/gm, '• ')
}

/** Calendar dates ("YYYY-MM-DD") are timezone-free: parse as local dates. */
export function parseLocalDate(value: string | null | undefined): Date | null {
  if (!value) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!m) return null
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
}

export function formatDueDate(value: string | null | undefined): string {
  const d = parseLocalDate(value)
  return d ? dateFmt.format(d) : '—'
}

/** Whole days from today (local) to the date; negative = past. */
export function daysUntil(value: string | null | undefined): number | null {
  const d = parseLocalDate(value)
  if (!d) return null
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((d.getTime() - today.getTime()) / 86_400_000)
}

export function todayISO(offsetDays = 0): string {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
