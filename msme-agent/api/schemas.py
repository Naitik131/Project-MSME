from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthOut(BaseModel):
    status: str
    database: str


class CustomerOut(BaseModel):
    id: int
    name: str
    phone: str
    email: str | None = None
    conversation_count: int
    open_event_count: int
    active_memory_count: int
    last_activity_at: datetime | None = None


class ConversationOut(BaseModel):
    id: int
    customer_id: int | None
    channel: str
    status: str
    created_at: datetime | None
    message_count: int
    last_message_at: datetime | None = None


class MessageOut(BaseModel):
    id: int
    conversation_id: int | None
    customer_id: int | None
    direction: str
    content: str
    channel: str
    created_at: datetime | None


class ConversationSummaryOut(BaseModel):
    conversation_id: int
    summary: str
    message_count: int
    last_message_id: int | None


class BusinessEventOut(BaseModel):
    id: int
    customer_id: int
    conversation_id: int
    source_message_id: int
    event_type: str
    title: str
    details: dict[str, Any]
    status: str
    confidence: float
    created_at: datetime | None


class MemoryOut(BaseModel):
    id: int
    type: str
    content: str
    confidence: float
    status: str = "active"
    source_message_id: int | None = None
    conversation_id: int | None = None
    superseded_by_id: int | None = None
    created_at: datetime | None = None


class TimelineItemOut(BaseModel):
    item_type: str
    timestamp: datetime
    title: str
    description: str
    conversation_id: int | None
    message_id: int | None
    event_id: int | None
    memory_id: int | None
    metadata: dict[str, Any]


class ProcessRequest(BaseModel):
    message_ids: list[int] | None = Field(
        default=None,
        description="Optional ids of newly saved messages to validate."
    )


class ComponentResultOut(BaseModel):
    status: str
    messages_processed: int
    last_message_id: int | None
    has_more: bool
    error: str | None
    memory_actions: dict[str, int] | None = None
    events_created: int | None = None
    events_duplicate: int | None = None
    event_ids: list[int] | None = None


class ProcessingResultOut(BaseModel):
    conversation_id: int
    customer_id: int | None
    status: str
    components: dict[str, ComponentResultOut]
    recommendations_created: int | None = None
    agent: dict[str, Any] | None = None


class ErrorOut(BaseModel):
    detail: str


# Action & approval layer

from datetime import date  # noqa: E402

Priority = str  # "high" | "medium" | "low" (validated in services)


class EvidenceFact(BaseModel):
    label: str
    value: str


class RecommendationEvidence(BaseModel):
    basis: str | None = None
    facts: list[EvidenceFact] = []
    source_quote: str | None = None
    source_message_excerpt: str | None = None
    inference: str | None = None
    extraction_confidence: float | None = None


class TaskOut(BaseModel):
    id: int
    title: str
    description: str
    customer_id: int
    conversation_id: int | None
    recommendation_id: int | None
    due_date: date | None
    priority: str
    status: str
    is_overdue: bool
    created_at: datetime | None
    updated_at: datetime | None
    completed_at: datetime | None


class RecommendationOut(BaseModel):
    id: int
    title: str
    description: str
    recommendation_type: str
    priority: str
    status: str
    customer_id: int
    conversation_id: int | None
    business_event_id: int | None
    memory_id: int | None
    source_message_id: int | None
    evidence: RecommendationEvidence
    decided_by: str | None
    decided_at: datetime | None
    decision_notes: str | None
    deferred_until: date | None
    task_id: int | None
    task_status: str | None
    created_at: datetime | None
    updated_at: datetime | None


class ApprovalResultOut(RecommendationOut):
    task_created: bool
    task: TaskOut | None = None


class GenerateRecommendationsRequest(BaseModel):
    customer_id: int | None = None


class GenerateRecommendationsOut(BaseModel):
    created: list[RecommendationOut]
    skipped_duplicates: int


class ApproveRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)
    create_task: bool = True
    due_date: date | None = None
    task_title: str | None = Field(default=None, max_length=200)
    task_priority: Priority | None = None


class RejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class DeferRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)
    deferred_until: date | None = None


class TaskCreate(BaseModel):
    title: str = Field(max_length=200)
    customer_id: int
    description: str = Field(default="", max_length=5000)
    conversation_id: int | None = None
    due_date: date | None = None
    priority: Priority = "medium"


class TaskUpdate(BaseModel):
    """Only fields present in the request body are changed."""
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    conversation_id: int | None = None
    due_date: date | None = None
    priority: Priority | None = None


class TaskActionRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)


class AuditEntryOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    action: str
    actor: str
    details: dict[str, Any]
    created_at: datetime | None


class WorkflowSummaryOut(BaseModel):
    pending_recommendations: int
    deferred_recommendations: int
    open_tasks: int
    overdue_tasks: int
    due_today_tasks: int


# Integrations & actions

class OperationOut(BaseModel):
    name: str
    kind: str
    description: str


class SyncRunOut(BaseModel):
    id: int
    status: str
    records_synced: int
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


class IntegrationOut(BaseModel):
    """Never contains credentials or credential references."""
    provider: str
    display_name: str
    description: str
    supports_sync: bool
    requires_credentials: bool
    available_permissions: list[str]
    operations: list[OperationOut]
    status: str
    permissions: list[str]
    has_credentials: bool
    connected_at: datetime | None
    last_sync_at: datetime | None
    last_sync_status: str | None
    last_error: str | None
    updated_at: datetime | None
    recent_syncs: list[SyncRunOut]


class ConnectRequest(BaseModel):
    permissions: list[str] = ["read"]
    config: dict[str, Any] = {}
    # Write-only: accepted on connect, encrypted at rest, never returned.
    credentials: dict[str, Any] | None = None


class PermissionsRequest(BaseModel):
    permissions: list[str]


class ActionDefinitionOut(BaseModel):
    name: str
    description: str
    provider: str
    operation: str
    permission: str
    requires_approval: bool
    input_schema: dict[str, Any]


class ActionProposeRequest(BaseModel):
    action_name: str
    input: dict[str, Any] = {}
    idempotency_key: str | None = Field(default=None, max_length=80)
    recommendation_id: int | None = None
    task_id: int | None = None
    source_type: str | None = Field(default=None, max_length=30)


class ActionOut(BaseModel):
    id: int
    action_name: str
    provider: str
    operation: str
    permission: str
    status: str
    requires_approval: bool
    input: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    attempts: int
    initiated_by: str
    source_type: str | None
    recommendation_id: int | None
    task_id: int | None
    customer_id: int | None = None
    conversation_id: int | None = None
    policy_mode: str | None = None
    autonomous: bool = False
    decided_by: str | None
    decided_at: datetime | None
    decision_notes: str | None
    created_at: datetime | None
    updated_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None


class ActionProposeOut(ActionOut):
    created: bool


class ActionDecisionRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)


# Agent autonomy & command centre

class ActionPolicyOut(BaseModel):
    action_name: str
    description: str
    provider: str
    permission: str
    mode: str
    default_mode: str
    is_default: bool
    autonomy_allowed: bool
    allowed_modes: list[str]


class ActionPolicyRequest(BaseModel):
    mode: str = Field(pattern="^(autonomous|approval_required|restricted)$")


class AgentMessageResultOut(BaseModel):
    message_id: int
    is_enquiry: bool
    outcome: str
    product: str | None = None
    quantity: float | None = None
    lookup_action_id: int | None = None
    lookup_status: str | None = None
    reply_action_id: int | None = None
    reply_status: str | None = None
    reply_body: str | None = None
    alert_id: int | None = None
    steps: list[str] = []


class AgentRunOut(BaseModel):
    conversation_id: int
    results: list[AgentMessageResultOut]
    errors: list[dict[str, Any]]


class AlertOut(BaseModel):
    kind: str
    severity: str
    title: str
    detail: str | None = None
    link: str | None = None


class CommandCentreOut(BaseModel):
    awaiting_approval: list[ActionOut]
    ready_to_execute: list[ActionOut]
    executing: list[ActionOut]
    failed: list[ActionOut]
    recent_autonomous: list[ActionOut]
    alerts: list[AlertOut]
