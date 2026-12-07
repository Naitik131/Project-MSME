import type { Tone } from './eventStyles'

export const ACTION_LABELS: Record<string, string> = {
  'mock.reply_to_customer': 'Reply to customer',
  'mock.check_inventory': 'Check inventory',
  'mock.send_message': 'Send message',
  'mock.create_note': 'Create note',
  'mock.list_contacts': 'List contacts',
}

export const actionLabel = (name: string) => ACTION_LABELS[name] ?? name

export const ACTION_STATUS_META: Record<string, { label: string; tone: Tone }> = {
  proposed: { label: 'Proposed', tone: 'blue' },
  awaiting_approval: { label: 'Awaiting approval', tone: 'amber' },
  approved: { label: 'Approved', tone: 'teal' },
  executing: { label: 'Executing', tone: 'violet' },
  completed: { label: 'Completed', tone: 'green' },
  failed: { label: 'Failed', tone: 'red' },
  rejected: { label: 'Rejected', tone: 'neutral' },
}

export const AUTONOMY_LABELS: Record<string, string> = {
  autonomous: 'Autonomous',
  approval_required: 'Needs approval',
  restricted: 'Restricted',
}

/** Must match actions/service.py MAX_ATTEMPTS. */
export const MAX_ATTEMPTS = 3
