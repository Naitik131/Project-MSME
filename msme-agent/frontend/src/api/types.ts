// Mirrors api/schemas.py in the FastAPI backend.
// Datetimes are ISO strings; SQLite values may lack a timezone (UTC).

export interface Health {
  status: string
  database: string
}

export interface Customer {
  id: number
  name: string
  phone: string
  email: string | null
  conversation_count: number
  open_event_count: number
  active_memory_count: number
  last_activity_at: string | null
}

export interface Conversation {
  id: number
  customer_id: number | null
  channel: string
  status: string
  created_at: string | null
  message_count: number
  last_message_at: string | null
}

export type MessageDirection = 'inbound' | 'outbound'

export interface Message {
  id: number
  conversation_id: number | null
  customer_id: number | null
  direction: MessageDirection | string
  content: string
  channel: string
  created_at: string | null
}

export interface ConversationSummary {
  conversation_id: number
  summary: string
  message_count: number
  last_message_id: number | null
}

export type EventType =
  | 'product_enquiry'
  | 'quotation_request'
  | 'order_confirmation'
  | 'order_modification'
  | 'payment_commitment'
  | 'payment_received'
  | 'delivery_update'
  | 'customer_complaint'
  | 'follow_up'
  | 'other'

export interface BusinessEventDetails {
  product?: string
  quantity?: number
  unit?: string
  amount?: number
  currency?: string
  date?: string
  notes?: string
  evidence?: string
  [key: string]: unknown
}

export interface BusinessEvent {
  id: number
  customer_id: number
  conversation_id: number
  source_message_id: number
  event_type: EventType | string
  title: string
  details: BusinessEventDetails
  status: string
  confidence: number
  created_at: string | null
}

export type MemoryType = 'preference' | 'interest' | 'commitment' | 'context'

export interface Memory {
  id: number
  type: MemoryType | string
  content: string
  confidence: number
  status: string
  source_message_id: number | null
  conversation_id: number | null
  superseded_by_id: number | null
  created_at: string | null
}

export type TimelineItemType =
  | 'conversation_started'
  | 'message'
  | 'business_event'
  | 'memory'
  | 'conversation_summary'

export interface TimelineItem {
  item_type: TimelineItemType | string
  timestamp: string
  title: string
  description: string
  conversation_id: number | null
  message_id: number | null
  event_id: number | null
  memory_id: number | null
  metadata: Record<string, unknown>
}

// Action & approval layer

export type Priority = 'high' | 'medium' | 'low'
export type RecommendationStatus = 'pending' | 'approved' | 'rejected' | 'deferred'
export type TaskStatus = 'open' | 'in_progress' | 'completed' | 'cancelled'

export interface EvidenceFact {
  label: string
  value: string
}

export interface RecommendationEvidence {
  basis: string | null
  facts: EvidenceFact[]
  source_quote: string | null
  source_message_excerpt: string | null
  inference: string | null
  extraction_confidence: number | null
}

export interface Recommendation {
  id: number
  title: string
  description: string
  recommendation_type: string
  priority: Priority | string
  status: RecommendationStatus | string
  customer_id: number
  conversation_id: number | null
  business_event_id: number | null
  memory_id: number | null
  source_message_id: number | null
  evidence: RecommendationEvidence
  decided_by: string | null
  decided_at: string | null
  decision_notes: string | null
  deferred_until: string | null
  task_id: number | null
  task_status: TaskStatus | string | null
  created_at: string | null
  updated_at: string | null
}

export interface Task {
  id: number
  title: string
  description: string
  customer_id: number
  conversation_id: number | null
  recommendation_id: number | null
  due_date: string | null
  priority: Priority | string
  status: TaskStatus | string
  is_overdue: boolean
  created_at: string | null
  updated_at: string | null
  completed_at: string | null
}

export interface ApprovalResult extends Recommendation {
  task_created: boolean
  task: Task | null
}

export interface WorkflowSummary {
  pending_recommendations: number
  deferred_recommendations: number
  open_tasks: number
  overdue_tasks: number
  due_today_tasks: number
}

export interface AuditEntry {
  id: number
  entity_type: string
  entity_id: number
  action: string
  actor: string
  details: Record<string, unknown>
  created_at: string | null
}

export interface ComponentResult {
  status: string
  messages_processed: number
  last_message_id: number | null
  has_more: boolean
  error: string | null
  memory_actions?: Record<string, number> | null
  events_created?: number | null
  events_duplicate?: number | null
}

export interface ProcessingResult {
  conversation_id: number
  customer_id: number | null
  status: string
  components: Record<string, ComponentResult>
  recommendations_created: number | null
  agent?: AgentRun | null
}

export interface TaskInput {
  title: string
  customer_id: number
  description?: string
  conversation_id?: number | null
  due_date?: string | null
  priority?: Priority
}

export type TaskChanges = Partial<Omit<TaskInput, 'customer_id'>>

export type IntegrationPermission = 'read' | 'write'

export interface IntegrationOperation {
  name: string
  kind: IntegrationPermission
  description: string
}

export interface IntegrationSyncRun {
  id: number
  status: 'running' | 'success' | 'failed'
  records_synced: number
  error: string | null
  started_at: string | null
  finished_at: string | null
}

/** Connection metadata only — the API never returns credentials. */
export interface Integration {
  provider: string
  display_name: string
  description: string
  supports_sync: boolean
  requires_credentials: boolean
  available_permissions: IntegrationPermission[]
  operations: IntegrationOperation[]
  status: 'not_connected' | 'connected' | 'disconnected' | 'error'
  permissions: IntegrationPermission[]
  has_credentials: boolean
  connected_at: string | null
  last_sync_at: string | null
  last_sync_status: string | null
  last_error: string | null
  updated_at: string | null
  recent_syncs: IntegrationSyncRun[]
}

export type ActionStatus =
  | 'proposed'
  | 'awaiting_approval'
  | 'approved'
  | 'executing'
  | 'completed'
  | 'failed'
  | 'rejected'

export type AutonomyMode = 'autonomous' | 'approval_required' | 'restricted'

export interface Action {
  id: number
  action_name: string
  provider: string
  operation: string
  permission: 'read' | 'write'
  status: ActionStatus
  requires_approval: boolean
  input: Record<string, unknown>
  result: { external_id: string | null; data: Record<string, unknown> } | null
  error: string | null
  attempts: number
  initiated_by: string
  source_type: string | null
  recommendation_id: number | null
  task_id: number | null
  customer_id: number | null
  conversation_id: number | null
  policy_mode: AutonomyMode | null
  autonomous: boolean
  decided_by: string | null
  decided_at: string | null
  decision_notes: string | null
  created_at: string | null
  updated_at: string | null
  started_at: string | null
  completed_at: string | null
}

export interface ActionPolicy {
  action_name: string
  description: string
  provider: string
  permission: 'read' | 'write'
  mode: AutonomyMode
  default_mode: AutonomyMode
  is_default: boolean
  autonomy_allowed: boolean
  allowed_modes: AutonomyMode[]
}

export interface CommandAlert {
  kind: string
  severity: 'high' | 'medium'
  title: string
  detail: string | null
  link: string | null
}

export interface CommandCentre {
  awaiting_approval: Action[]
  ready_to_execute: Action[]
  executing: Action[]
  failed: Action[]
  recent_autonomous: Action[]
  alerts: CommandAlert[]
}

export interface AgentMessageResult {
  message_id: number
  is_enquiry: boolean
  outcome: string
  product: string | null
  quantity: number | null
  lookup_action_id: number | null
  lookup_status: string | null
  reply_action_id: number | null
  reply_status: string | null
  reply_body: string | null
  alert_id: number | null
  steps: string[]
}

export interface AgentRun {
  conversation_id: number
  results: AgentMessageResult[]
  errors: { message_id: number; error: string }[]
}
