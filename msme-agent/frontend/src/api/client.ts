import type {
  Action,
  ActionPolicy,
  AgentRun,
  AutonomyMode,
  CommandCentre,
  ApprovalResult,
  AuditEntry,
  ProcessingResult,
  Recommendation,
  Task,
  TaskChanges,
  TaskInput,
  WorkflowSummary,
  BusinessEvent,
  Conversation,
  ConversationSummary,
  Customer,
  Health,
  Integration,
  IntegrationPermission,
  Memory,
  Message,
  TimelineItem,
} from './types'

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type Query = Record<string, string | number | boolean | undefined | null>

async function request<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'PUT',
  path: string,
  options: { query?: Query; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  const url = new URL(API_BASE_URL + path)
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, String(value))
  }

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(url, {
      method,
      headers,
      signal: options.signal,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err
    throw new ApiError(0, `Cannot reach the backend at ${API_BASE_URL}. Is it running?`)
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') detail = body.detail
      // FastAPI validation errors: [{loc, msg, ...}]
      else if (Array.isArray(body?.detail) && body.detail.length) {
        detail = body.detail
          .map((d: { loc?: unknown[]; msg?: string }) => {
            const field = d.loc?.filter((p) => p !== 'body' && p !== 'query').join('.')
            return field ? `${field}: ${d.msg}` : d.msg
          })
          .join('; ')
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail)
  }

  return response.json() as Promise<T>
}

const get = <T,>(path: string, query?: Query, signal?: AbortSignal) =>
  request<T>('GET', path, { query, signal })
const post = <T,>(path: string, body?: unknown) => request<T>('POST', path, { body: body ?? {} })
const patch = <T,>(path: string, body: unknown) => request<T>('PATCH', path, { body })
const put = <T,>(path: string, body: unknown) => request<T>('PUT', path, { body })

/** Maps a 404 to null, for resources that may legitimately not exist yet. */
async function orNull<T>(promise: Promise<T>): Promise<T | null> {
  try {
    return await promise
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null
    throw err
  }
}

// Collection limits accepted by the backend.
export const LIST_LIMIT = 500

export const api = {
  health: (s?: AbortSignal) => get<Health>('/health', undefined, s),

  customers: (s?: AbortSignal) => get<Customer[]>('/customers', { limit: LIST_LIMIT }, s),
  customer: (id: number, s?: AbortSignal) => get<Customer>(`/customers/${id}`, undefined, s),
  customerTimeline: (id: number, includeMessages: boolean, s?: AbortSignal) =>
    get<TimelineItem[]>(
      `/customers/${id}/timeline`,
      { include_messages: includeMessages, limit: 1000 },
      s,
    ),
  customerEvents: (id: number, s?: AbortSignal) =>
    get<BusinessEvent[]>(`/customers/${id}/events`, undefined, s),
  customerMemories: (id: number, includeHistory = false, s?: AbortSignal) =>
    get<Memory[]>(`/customers/${id}/memories`, { include_history: includeHistory }, s),
  customerConversations: (id: number, s?: AbortSignal) =>
    get<Conversation[]>(`/customers/${id}/conversations`, undefined, s),

  events: (limit = 50, s?: AbortSignal) => get<BusinessEvent[]>('/events', { limit }, s),

  conversations: (s?: AbortSignal) =>
    get<Conversation[]>('/conversations', { limit: LIST_LIMIT }, s),
  conversation: (id: number, s?: AbortSignal) =>
    get<Conversation>(`/conversations/${id}`, undefined, s),
  conversationMessages: (id: number, s?: AbortSignal) =>
    get<Message[]>(`/conversations/${id}/messages`, { limit: 1000 }, s),
  conversationSummary: (id: number, s?: AbortSignal) =>
    orNull(get<ConversationSummary>(`/conversations/${id}/summary`, undefined, s)),
  conversationEvents: (id: number, s?: AbortSignal) =>
    get<BusinessEvent[]>(`/conversations/${id}/events`, undefined, s),

  processConversation: (id: number) => post<ProcessingResult>(`/conversations/${id}/process`),

  workflowSummary: (s?: AbortSignal) => get<WorkflowSummary>('/workflow/summary', undefined, s),

  recommendations: (
    filters: { status?: string; recommendation_type?: string; customer_id?: number; priority?: string; limit?: number } = {},
    s?: AbortSignal,
  ) => get<Recommendation[]>('/recommendations', { limit: LIST_LIMIT, ...filters }, s),
  generateRecommendations: (customerId?: number) =>
    post<{ created: Recommendation[]; skipped_duplicates: number }>('/recommendations/generate', {
      customer_id: customerId ?? null,
    }),
  approveRecommendation: (
    id: number,
    body: { notes?: string; create_task?: boolean; due_date?: string | null; task_title?: string; task_priority?: string },
  ) => post<ApprovalResult>(`/recommendations/${id}/approve`, body),
  rejectRecommendation: (id: number, reason?: string) =>
    post<Recommendation>(`/recommendations/${id}/reject`, { reason }),
  deferRecommendation: (id: number, body: { notes?: string; deferred_until?: string | null }) =>
    post<Recommendation>(`/recommendations/${id}/defer`, body),

  tasks: (
    filters: { status?: string; priority?: string; customer_id?: number; overdue?: boolean; limit?: number } = {},
    s?: AbortSignal,
  ) => get<Task[]>('/tasks', { limit: LIST_LIMIT, ...filters }, s),
  createTask: (body: TaskInput) => post<Task>('/tasks', body),
  updateTask: (id: number, changes: TaskChanges) => patch<Task>(`/tasks/${id}`, changes),
  startTask: (id: number) => post<Task>(`/tasks/${id}/start`),
  completeTask: (id: number, notes?: string) => post<Task>(`/tasks/${id}/complete`, { notes }),
  cancelTask: (id: number, notes?: string) => post<Task>(`/tasks/${id}/cancel`, { notes }),

  audit: (filters: { entity_type?: string; entity_id?: number; limit?: number } = {}, s?: AbortSignal) =>
    get<AuditEntry[]>('/audit', filters, s),

  integrations: (s?: AbortSignal) => get<Integration[]>('/integrations', undefined, s),
  connectIntegration: (provider: string, permissions: IntegrationPermission[]) =>
    post<Integration>(`/integrations/${provider}/connect`, { permissions }),
  disconnectIntegration: (provider: string) => post<Integration>(`/integrations/${provider}/disconnect`),
  updateIntegrationPermissions: (provider: string, permissions: IntegrationPermission[]) =>
    put<Integration>(`/integrations/${provider}/permissions`, { permissions }),
  syncIntegration: (provider: string) => post<Integration>(`/integrations/${provider}/sync`),

  commandCentre: (s?: AbortSignal) => get<CommandCentre>('/command-centre', undefined, s),
  action: (id: number, s?: AbortSignal) => get<Action>(`/actions/${id}`, undefined, s),
  approveAction: (id: number, notes?: string) => post<Action>(`/actions/${id}/approve`, { notes }),
  rejectAction: (id: number, notes?: string) => post<Action>(`/actions/${id}/reject`, { notes }),
  executeAction: (id: number) => post<Action>(`/actions/${id}/execute`),
  actionPolicies: (s?: AbortSignal) => get<ActionPolicy[]>('/actions/policies', undefined, s),
  setActionPolicy: (name: string, mode: AutonomyMode) =>
    put<ActionPolicy>(`/actions/policies/${encodeURIComponent(name)}`, { mode }),
  runAgent: (conversationId: number) => post<AgentRun>(`/conversations/${conversationId}/agent/run`),
}
