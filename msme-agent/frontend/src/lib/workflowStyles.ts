import type { Tone } from './eventStyles'

export const PRIORITY_META: Record<string, { label: string; tone: Tone; rank: number }> = {
  high: { label: 'High', tone: 'red', rank: 0 },
  medium: { label: 'Medium', tone: 'amber', rank: 1 },
  low: { label: 'Low', tone: 'neutral', rank: 2 },
}

export const RECOMMENDATION_STATUS_META: Record<string, { label: string; tone: Tone }> = {
  pending: { label: 'Pending', tone: 'blue' },
  approved: { label: 'Approved', tone: 'green' },
  rejected: { label: 'Rejected', tone: 'neutral' },
  deferred: { label: 'Deferred', tone: 'violet' },
}

export const TASK_STATUS_META: Record<string, { label: string; tone: Tone }> = {
  open: { label: 'Open', tone: 'blue' },
  in_progress: { label: 'In progress', tone: 'amber' },
  completed: { label: 'Completed', tone: 'green' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
}

// Mirrors services/recommendations.py RECOMMENDATION_TYPES (labels only).
export const RECOMMENDATION_TYPE_LABELS: Record<string, string> = {
  respond_to_enquiry: 'Reply to enquiry',
  follow_up_enquiry: 'Follow up on enquiry',
  send_quotation: 'Send quotation',
  follow_up_quotation: 'Follow up on quotation',
  review_order_confirmation: 'Review order confirmation',
  review_order_modification: 'Review order change',
  check_payment_commitment: 'Check payment commitment',
  verify_payment: 'Verify reported payment',
  review_delivery_update: 'Review delivery update',
  resolve_complaint: 'Resolve complaint',
  scheduled_follow_up: 'Scheduled follow-up',
  follow_up_commitment: 'Customer commitment',
  check_inventory: 'Verify stock manually',
}

export const recommendationTypeLabel = (type: string) =>
  RECOMMENDATION_TYPE_LABELS[type] ?? type.replace(/_/g, ' ')
