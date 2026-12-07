"""FastAPI backend for the owner dashboard.

Route handlers only translate HTTP <-> service calls; business logic
lives in database.operations and services.*.

Run: .venv/bin/uvicorn api.app:app --reload
"""
import logging
import os

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi import Response
from fastapi.responses import JSONResponse

from api.schemas import (
    ActionPolicyOut,
    ActionPolicyRequest,
    AgentRunOut,
    CommandCentreOut,
    ActionDecisionRequest,
    ActionDefinitionOut,
    ActionOut,
    ActionProposeOut,
    ActionProposeRequest,
    ConnectRequest,
    IntegrationOut,
    PermissionsRequest,
    ApprovalResultOut,
    ApproveRequest,
    AuditEntryOut,
    DeferRequest,
    GenerateRecommendationsOut,
    GenerateRecommendationsRequest,
    RecommendationOut,
    RejectRequest,
    TaskActionRequest,
    TaskCreate,
    TaskOut,
    TaskUpdate,
    WorkflowSummaryOut,
    BusinessEventOut,
    ConversationOut,
    ConversationSummaryOut,
    CustomerOut,
    HealthOut,
    MemoryOut,
    MessageOut,
    ProcessingResultOut,
    ProcessRequest,
    TimelineItemOut,
)
from database import operations as ops
from services import audit, intelligence, recommendations, tasks
from services.errors import (
    ConflictError,
    InvalidReferenceError,
    NotFoundError,
    PermissionDeniedError,
)
from actions import policy as action_policy, service as action_service
from agent import action_agent
from services.command_centre import command_centre
from database.models import DEFAULT_WORKSPACE_ID
from integrations import manager as integrations
from integrations.credentials import CredentialStoreError
from services.timeline import CustomerNotFoundError, build_customer_timeline

logger = logging.getLogger("msme.api")

app = FastAPI(title="MSME Back-Office Intelligence API", version="0.1.0")


# Registered before CORSMiddleware so it sits INSIDE it: unexpected errors
# become a JSON 500 that still carries CORS headers (otherwise browsers
# report a misleading network error). Never leaks internal details.
@app.middleware("http")
async def catch_unhandled_errors(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})


# Browser access for the dashboard. Comma-separated origins via env.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ],
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["Content-Type"],
)


# Dependencies

def get_workspace_id() -> int:
    """Single-workspace for now; replace with auth-derived workspace later."""
    return DEFAULT_WORKSPACE_ID


def get_ai_components():
    """Overridden in tests. Real components are created lazily."""
    return None  # None => intelligence.default_components()


def _require_customer(customer_id):
    customer = ops.get_customer(customer_id)
    if customer is None:
        raise HTTPException(404, f"Customer {customer_id} not found.")
    return customer


def _require_conversation(conversation_id):
    conversation = ops.get_conversation_details(conversation_id)
    if conversation is None:
        raise HTTPException(404, f"Conversation {conversation_id} not found.")
    return conversation


# Error handling (never leak internals, prompts or keys)

@app.exception_handler(NotFoundError)
async def not_found(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidReferenceError)
async def invalid_reference(request: Request, exc: InvalidReferenceError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
async def conflict(request: Request, exc: ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(PermissionDeniedError)
async def permission_denied(request: Request, exc: PermissionDeniedError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(CredentialStoreError)
async def credential_store_error(request: Request, exc: CredentialStoreError):
    logger.error("Credential store error: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "Credential storage is not available."})


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


# Health

@app.get("/health", response_model=HealthOut)
def health():
    try:
        missing = ops.missing_tables()
        if missing:
            logger.error("Database needs migration; missing tables: %s", missing)
            return JSONResponse(
                status_code=503,
                content={"status": "degraded", "database": "migration_required"},
            )
        return {"status": "ok", "database": "ok"}
    except Exception:
        logger.exception("Database health check failed")
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unavailable"},
        )


# Customers

@app.get("/customers", response_model=list[CustomerOut])
def list_customers(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return ops.list_customers_with_stats(limit=limit, offset=offset)


@app.get("/customers/{customer_id}", response_model=CustomerOut)
def customer_details(customer_id: int):
    return _require_customer(customer_id)


@app.get("/customers/{customer_id}/timeline", response_model=list[TimelineItemOut])
def customer_timeline(
    customer_id: int,
    include_messages: bool = True,
    item_type: list[str] | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
):
    try:
        return build_customer_timeline(
            customer_id,
            include_messages=include_messages,
            item_types=item_type,
            limit=limit,
        )
    except CustomerNotFoundError as exc:
        raise HTTPException(404, str(exc))


@app.get("/customers/{customer_id}/events", response_model=list[BusinessEventOut])
def customer_events(customer_id: int, event_type: str | None = None):
    _require_customer(customer_id)
    if event_type is not None and event_type not in ops.BUSINESS_EVENT_TYPES:
        raise HTTPException(422, f"Unknown event_type: {event_type}")
    return ops.get_customer_events(customer_id, event_type=event_type)


@app.get("/customers/{customer_id}/memories", response_model=list[MemoryOut])
def customer_memories(customer_id: int, include_history: bool = False):
    _require_customer(customer_id)
    if include_history:
        return ops.get_customer_memory_history(customer_id)
    return ops.get_customer_memories(customer_id)


@app.get("/customers/{customer_id}/conversations", response_model=list[ConversationOut])
def customer_conversations(customer_id: int):
    _require_customer(customer_id)
    return ops.list_conversations(customer_id=customer_id)


# Business events (all customers)

@app.get("/events", response_model=list[BusinessEventOut])
def recent_events(
    event_type: str | None = None,
    limit: int = Query(50, ge=1, le=500),
):
    if event_type is not None and event_type not in ops.BUSINESS_EVENT_TYPES:
        raise HTTPException(422, f"Unknown event_type: {event_type}")
    return ops.list_recent_events(limit=limit, event_type=event_type)


# Conversations

@app.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    customer_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return ops.list_conversations(customer_id=customer_id, limit=limit, offset=offset)


@app.get("/conversations/{conversation_id}", response_model=ConversationOut)
def conversation_details(conversation_id: int):
    return _require_conversation(conversation_id)


@app.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def conversation_messages(
    conversation_id: int,
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    _require_conversation(conversation_id)
    return ops.get_conversation_messages(conversation_id, limit=limit, offset=offset)


@app.get("/conversations/{conversation_id}/summary", response_model=ConversationSummaryOut)
def conversation_summary(conversation_id: int):
    _require_conversation(conversation_id)
    summary = ops.get_conversation_summary(conversation_id)
    if summary is None:
        raise HTTPException(404, "No summary yet for this conversation.")
    return {"conversation_id": conversation_id, **summary}


@app.get("/conversations/{conversation_id}/events", response_model=list[BusinessEventOut])
def conversation_events(conversation_id: int):
    _require_conversation(conversation_id)
    return ops.get_conversation_events(conversation_id)


@app.post("/conversations/{conversation_id}/process", response_model=ProcessingResultOut)
def process_conversation(
    conversation_id: int,
    body: ProcessRequest | None = None,
    components=Depends(get_ai_components),
):
    try:
        result = intelligence.process_conversation(
            conversation_id,
            new_message_ids=body.message_ids if body else None,
            components=components,
        )
    except intelligence.ConversationNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except intelligence.InvalidMessageReferenceError as exc:
        raise HTTPException(422, str(exc))
    except intelligence.ProcessingInProgressError as exc:
        raise HTTPException(409, str(exc))
    except intelligence.AIConfigurationError:
        raise HTTPException(503, "AI processing is not configured.")

    # Deterministic, no AI: turn any new evidence into recommendations.
    if result["customer_id"] is not None:
        try:
            generated = recommendations.generate_recommendations(
                customer_id=result["customer_id"]
            )
            result["recommendations_created"] = len(generated["created"])
        except Exception:
            logger.exception("Recommendation generation failed after processing")

    # Deterministic enquiry agent: proposes/executes actions under policy.
    try:
        result["agent"] = action_agent.run_for_conversation(conversation_id, DEFAULT_WORKSPACE_ID)
    except Exception:
        logger.exception("Enquiry agent failed after processing")
    return result


@app.post("/conversations/{conversation_id}/agent/run", response_model=AgentRunOut)
def run_conversation_agent(conversation_id: int, workspace_id: int = Depends(get_workspace_id)):
    """Run only the enquiry agent (no AI calls) on new inbound messages."""
    _require_conversation(conversation_id)
    return action_agent.run_for_conversation(conversation_id, workspace_id)


@app.get("/command-centre", response_model=CommandCentreOut)
def get_command_centre(workspace_id: int = Depends(get_workspace_id)):
    return command_centre(workspace_id)


# Workflow summary

@app.get("/workflow/summary", response_model=WorkflowSummaryOut)
def workflow_summary():
    return {**recommendations.recommendation_counts(), **tasks.task_counts()}


# Recommendations

@app.get("/recommendations", response_model=list[RecommendationOut])
def list_recommendations(
    status: str | None = None,
    recommendation_type: str | None = None,
    customer_id: int | None = None,
    priority: str | None = None,
    limit: int = Query(200, ge=1, le=500),
):
    return recommendations.list_recommendations(
        status=status,
        recommendation_type=recommendation_type,
        customer_id=customer_id,
        priority=priority,
        limit=limit,
    )


@app.post("/recommendations/generate", response_model=GenerateRecommendationsOut)
def generate_recommendations(body: GenerateRecommendationsRequest | None = None):
    customer_id = body.customer_id if body else None
    if customer_id is not None:
        _require_customer(customer_id)
    return recommendations.generate_recommendations(customer_id=customer_id)


@app.get("/recommendations/{recommendation_id}", response_model=RecommendationOut)
def recommendation_details(recommendation_id: int):
    return recommendations.get_recommendation(recommendation_id)


@app.post("/recommendations/{recommendation_id}/approve", response_model=ApprovalResultOut)
def approve_recommendation(recommendation_id: int, body: ApproveRequest | None = None):
    body = body or ApproveRequest()
    return recommendations.approve(
        recommendation_id,
        notes=body.notes,
        create_task=body.create_task,
        due_date=body.due_date,
        task_title=body.task_title,
        task_priority=body.task_priority,
    )


@app.post("/recommendations/{recommendation_id}/reject", response_model=RecommendationOut)
def reject_recommendation(recommendation_id: int, body: RejectRequest | None = None):
    return recommendations.reject(recommendation_id, reason=body.reason if body else None)


@app.post("/recommendations/{recommendation_id}/defer", response_model=RecommendationOut)
def defer_recommendation(recommendation_id: int, body: DeferRequest | None = None):
    body = body or DeferRequest()
    return recommendations.defer(
        recommendation_id, notes=body.notes, deferred_until=body.deferred_until
    )


# Tasks

@app.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    status: str | None = None,
    priority: str | None = None,
    customer_id: int | None = None,
    overdue: bool | None = None,
    limit: int = Query(200, ge=1, le=500),
):
    return tasks.list_tasks(
        status=status,
        priority=priority,
        customer_id=customer_id,
        overdue=overdue,
        limit=limit,
    )


@app.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(body: TaskCreate):
    return tasks.create_task(**body.model_dump())


@app.get("/tasks/{task_id}", response_model=TaskOut)
def task_details(task_id: int):
    return tasks.get_task(task_id)


@app.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate):
    changes = body.model_dump(exclude_unset=True)
    for field in ("title", "priority"):
        if field in changes and changes[field] is None:
            raise HTTPException(422, f"{field} cannot be null.")
    return tasks.update_task(task_id, changes)


@app.post("/tasks/{task_id}/start", response_model=TaskOut)
def start_task(task_id: int):
    return tasks.start_task(task_id)


@app.post("/tasks/{task_id}/complete", response_model=TaskOut)
def complete_task(task_id: int, body: TaskActionRequest | None = None):
    return tasks.complete_task(task_id, notes=body.notes if body else None)


@app.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: int, body: TaskActionRequest | None = None):
    return tasks.cancel_task(task_id, reason=body.notes if body else None)


# Audit

@app.get("/audit", response_model=list[AuditEntryOut])
def audit_history(
    entity_type: str | None = Query(None, pattern="^(recommendation|task|action|integration|action_policy|conversation)$"),
    entity_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    return audit.list_audit(entity_type=entity_type, entity_id=entity_id, limit=limit)


# Integrations (workspace-scoped)

@app.get("/integrations", response_model=list[IntegrationOut])
def list_integrations(workspace_id: int = Depends(get_workspace_id)):
    return integrations.list_integrations(workspace_id)


@app.get("/integrations/{provider}", response_model=IntegrationOut)
def integration_details(provider: str, workspace_id: int = Depends(get_workspace_id)):
    return integrations.get_integration(workspace_id, provider)


@app.post("/integrations/{provider}/connect", response_model=IntegrationOut)
def connect_integration(
    provider: str,
    body: ConnectRequest | None = None,
    workspace_id: int = Depends(get_workspace_id),
):
    body = body or ConnectRequest()
    return integrations.connect(
        workspace_id, provider,
        permissions=body.permissions, config=body.config, secrets=body.credentials,
    )


@app.post("/integrations/{provider}/disconnect", response_model=IntegrationOut)
def disconnect_integration(provider: str, workspace_id: int = Depends(get_workspace_id)):
    return integrations.disconnect(workspace_id, provider)


@app.put("/integrations/{provider}/permissions", response_model=IntegrationOut)
def update_integration_permissions(
    provider: str,
    body: PermissionsRequest,
    workspace_id: int = Depends(get_workspace_id),
):
    return integrations.update_permissions(workspace_id, provider, body.permissions)


@app.post("/integrations/{provider}/sync", response_model=IntegrationOut)
def sync_integration(provider: str, workspace_id: int = Depends(get_workspace_id)):
    return integrations.sync(workspace_id, provider)


# Actions (tool execution)

@app.get("/actions/definitions", response_model=list[ActionDefinitionOut])
def action_definitions():
    return action_service.list_definitions()


@app.get("/actions", response_model=list[ActionOut])
def list_actions(
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    workspace_id: int = Depends(get_workspace_id),
):
    return action_service.list_actions(workspace_id, status=status, limit=limit)


@app.post("/actions", response_model=ActionProposeOut)
def propose_action(
    body: ActionProposeRequest,
    response: Response,
    workspace_id: int = Depends(get_workspace_id),
):
    action, created = action_service.propose(
        workspace_id,
        body.action_name,
        body.input,
        source_type=body.source_type,
        recommendation_id=body.recommendation_id,
        task_id=body.task_id,
        idempotency_key=body.idempotency_key,
    )
    response.status_code = 201 if created else 200
    return {**action, "created": created}


@app.get("/actions/policies", response_model=list[ActionPolicyOut])
def list_action_policies(workspace_id: int = Depends(get_workspace_id)):
    return action_policy.list_policies(workspace_id)


@app.put("/actions/policies/{action_name}", response_model=ActionPolicyOut)
def set_action_policy(action_name: str, body: ActionPolicyRequest,
                      workspace_id: int = Depends(get_workspace_id)):
    return action_policy.set_policy(workspace_id, action_name, body.mode)


@app.get("/actions/{action_id}", response_model=ActionOut)
def action_details(action_id: int, workspace_id: int = Depends(get_workspace_id)):
    return action_service.get_action(workspace_id, action_id)


@app.post("/actions/{action_id}/approve", response_model=ActionOut)
def approve_action(
    action_id: int,
    body: ActionDecisionRequest | None = None,
    workspace_id: int = Depends(get_workspace_id),
):
    return action_service.approve(workspace_id, action_id, notes=body.notes if body else None)


@app.post("/actions/{action_id}/reject", response_model=ActionOut)
def reject_action(
    action_id: int,
    body: ActionDecisionRequest | None = None,
    workspace_id: int = Depends(get_workspace_id),
):
    return action_service.reject(workspace_id, action_id, reason=body.notes if body else None)


@app.post("/actions/{action_id}/execute", response_model=ActionOut)
def execute_action(action_id: int, workspace_id: int = Depends(get_workspace_id)):
    return action_service.execute(workspace_id, action_id)
