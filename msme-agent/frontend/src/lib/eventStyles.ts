// Presentation metadata for backend event types (labels/colours only).

export type Tone = 'neutral' | 'blue' | 'violet' | 'green' | 'amber' | 'red' | 'teal'

export const EVENT_META: Record<string, { label: string; tone: Tone }> = {
  product_enquiry: { label: 'Product enquiry', tone: 'neutral' },
  quotation_request: { label: 'Quotation request', tone: 'blue' },
  order_confirmation: { label: 'Order confirmed', tone: 'green' },
  order_modification: { label: 'Order modified', tone: 'violet' },
  payment_commitment: { label: 'Payment promised', tone: 'amber' },
  payment_received: { label: 'Payment received', tone: 'green' },
  delivery_update: { label: 'Delivery update', tone: 'teal' },
  customer_complaint: { label: 'Complaint', tone: 'red' },
  follow_up: { label: 'Follow-up', tone: 'blue' },
  other: { label: 'Other', tone: 'neutral' },
}

export function eventMeta(type: string) {
  return EVENT_META[type] ?? { label: type.replace(/_/g, ' '), tone: 'neutral' as Tone }
}

/** Event types that represent commitments or problems an owner should see. */
export const ATTENTION_EVENT_TYPES = new Set([
  'order_confirmation',
  'order_modification',
  'payment_commitment',
  'payment_received',
  'delivery_update',
  'customer_complaint',
  'follow_up',
])

export const MEMORY_TYPE_LABELS: Record<string, string> = {
  preference: 'Preferences',
  interest: 'Interests',
  commitment: 'Commitments',
  context: 'Context',
}

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-zinc-100 text-zinc-700 ring-zinc-200',
  blue: 'bg-sky-50 text-sky-700 ring-sky-200',
  violet: 'bg-violet-50 text-violet-700 ring-violet-200',
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  amber: 'bg-amber-50 text-amber-800 ring-amber-200',
  red: 'bg-rose-50 text-rose-700 ring-rose-200',
  teal: 'bg-teal-50 text-teal-700 ring-teal-200',
}

export const TONE_BAR: Record<Tone, string> = {
  neutral: 'bg-zinc-400',
  blue: 'bg-sky-500',
  violet: 'bg-violet-500',
  green: 'bg-emerald-500',
  amber: 'bg-amber-500',
  red: 'bg-rose-500',
  teal: 'bg-teal-500',
}
