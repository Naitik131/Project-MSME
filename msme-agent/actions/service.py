"""Action execution service: propose -> approve -> execute, with guarantees.

* Permissions are checked against the workspace's integration connection
  immediately before every execution.
* Actions that require approval cannot execute until approved by the owner.
* Idempotency: proposals are deduplicated by idempotency key, and execution
  is claimed with a conditional UPDATE so it can run at most once at a time;
  completed actions are never re-run. The key is also passed to the
  connector so external writes are idempotent across retries.
* An action is "completed" only if the connector reports a verified result.
* Agents/LLMs only ever see action definitions and execution records; they
  never receive connectors or credentials.
"""
import hashlib
import json
import logging
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import select, update

from actions import policy, registry
from database import operations as ops
from database.models import ActionExecution, Conversation, Customer, FollowUpTask, Recommendation
from integrations import manager
from services import audit
from services.errors import ConflictError, InvalidReferenceError, NotFoundError, PermissionDeniedError

logger = logging.getLogger("msme.actions")

STATUSES = ("proposed", "awaiting_approval", "approved", "executing",
            "completed", "failed", "rejected")
MAX_ATTEMPTS = 3


def _now():
    return datetime.now(timezone.utc)


def definition_to_dict(d):
    return {
        "name": d.name,
        "description": d.description,
        "provider": d.provider,
        "operation": d.operation,
        "permission": d.permission,
        "requires_approval": d.requires_approval,
        "input_schema": d.input_schema(),
    }


def list_definitions():
    return [definition_to_dict(d) for d in registry.all_actions()]


def _to_dict(a: ActionExecution):
    return {
        "id": a.id,
        "action_name": a.action_name,
        "provider": a.provider,
        "operation": a.operation,
        "permission": a.permission,
        "status": a.status,
        "requires_approval": a.requires_approval,
        "input": json.loads(a.input or "{}"),
        "result": json.loads(a.result) if a.result else None,
        "error": a.error,
        "attempts": a.attempts,
        "initiated_by": a.initiated_by,
        "source_type": a.source_type,
        "recommendation_id": a.recommendation_id,
        "task_id": a.task_id,
        "customer_id": a.customer_id,
        "conversation_id": a.conversation_id,
        "policy_mode": a.policy_mode,
        "autonomous": a.policy_mode == "autonomous" and a.decided_at is None,
        "decided_by": a.decided_by,
        "decided_at": a.decided_at,
        "decision_notes": a.decision_notes,
        "created_at": a.created_at,
        "updated_at": a.updated_at,
        "started_at": a.started_at,
        "completed_at": a.completed_at,
    }


def _definition(name):
    d = registry.get(name)
    if d is None:
        raise InvalidReferenceError(f"Unknown action '{name}'.")
    return d


def _validate_input(definition, params):
    try:
        return definition.input_model.model_validate(params or {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in exc.errors()
        )
        raise InvalidReferenceError(f"Invalid input for {definition.name}: {problems}")


def _get(session, workspace_id, action_id):
    a = session.get(ActionExecution, action_id)
    if a is None or a.workspace_id != workspace_id:
        raise NotFoundError(f"Action {action_id} not found.")
    return a


# Proposals & decisions

def propose(
    workspace_id: int,
    action_name: str,
    params: dict | None = None,
    initiated_by: str = audit.OWNER,
    source_type: str | None = None,
    recommendation_id: int | None = None,
    task_id: int | None = None,
    idempotency_key: str | None = None,
    customer_id: int | None = None,
    conversation_id: int | None = None,
):
    """Record a proposed action. Returns (action_dict, created).

    Agent-initiated proposals are subject to the workspace autonomy policy:
    restricted actions are recorded as rejected (blocked) and never run.
    """
    definition = _definition(action_name)
    validated = _validate_input(definition, params)
    canonical = json.dumps(validated.model_dump(), sort_keys=True, default=str)

    if idempotency_key is None:
        idempotency_key = hashlib.sha256(json.dumps(
            [action_name, canonical, source_type, recommendation_id, task_id]
        ).encode()).hexdigest()[:40]
    scoped_key = f"{workspace_id}:{idempotency_key}"[:100]

    with ops.SessionLocal() as session:
        with session.begin():
            manager.ensure_workspace(session, workspace_id)
            existing = session.scalar(
                select(ActionExecution).where(ActionExecution.idempotency_key == scoped_key)
            )
            if existing is not None:
                return _to_dict(existing), False

            if recommendation_id is not None and session.get(Recommendation, recommendation_id) is None:
                raise InvalidReferenceError(f"Recommendation {recommendation_id} does not exist.")
            if task_id is not None and session.get(FollowUpTask, task_id) is None:
                raise InvalidReferenceError(f"Task {task_id} does not exist.")
            if customer_id is not None and session.get(Customer, customer_id) is None:
                raise InvalidReferenceError(f"Customer {customer_id} does not exist.")
            if conversation_id is not None and session.get(Conversation, conversation_id) is None:
                raise InvalidReferenceError(f"Conversation {conversation_id} does not exist.")

            initiated_by = (initiated_by or audit.OWNER)[:50]
            mode = None
            if policy.is_agent(initiated_by):
                mode = policy.effective_mode(session, workspace_id, definition)
                requires_approval = mode != "autonomous"
            else:
                requires_approval = definition.requires_approval
            if mode == "restricted":
                status = "rejected"
            elif requires_approval:
                status = "awaiting_approval"
            else:
                status = "proposed"

            action = ActionExecution(
                workspace_id=workspace_id,
                action_name=action_name,
                provider=definition.provider,
                operation=definition.operation,
                permission=definition.permission,
                requires_approval=requires_approval,
                status=status,
                idempotency_key=scoped_key,
                input=canonical,
                initiated_by=initiated_by,
                source_type=source_type,
                recommendation_id=recommendation_id,
                task_id=task_id,
                customer_id=customer_id,
                conversation_id=conversation_id,
                policy_mode=mode,
                attempts=0,
            )
            if mode == "restricted":
                action.decided_by = "policy"
                action.decided_at = _now()
                action.decision_notes = "Restricted by policy: agents may not run this action."
            session.add(action)
            session.flush()
            audit.record(session, "action", action.id, "action.proposed", {
                "action_name": action_name,
                "status": action.status,
                "policy_mode": mode,
                "recommendation_id": recommendation_id,
                "task_id": task_id,
            }, actor=action.initiated_by)
            if mode == "restricted":
                audit.record(session, "action", action.id, "action.blocked",
                             {"reason": action.decision_notes}, actor="policy")
            result = _to_dict(action)
    return result, True


def approve(workspace_id: int, action_id: int, notes: str | None = None):
    with ops.SessionLocal() as session:
        with session.begin():
            a = _get(session, workspace_id, action_id)
            if a.status in ("approved", "executing", "completed", "failed") and a.decided_at:
                return _to_dict(a)  # idempotent
            if a.status != "awaiting_approval":
                raise ConflictError(f"A {a.status} action cannot be approved.")
            a.status = "approved"
            a.decided_by = audit.OWNER
            a.decided_at = _now()
            a.decision_notes = (notes or "").strip() or None
            audit.record(session, "action", a.id, "action.approved", {"notes": a.decision_notes})
            return _to_dict(a)


def reject(workspace_id: int, action_id: int, reason: str | None = None):
    with ops.SessionLocal() as session:
        with session.begin():
            a = _get(session, workspace_id, action_id)
            if a.status == "rejected":
                return _to_dict(a)
            if a.status not in ("awaiting_approval", "proposed"):
                raise ConflictError(f"A {a.status} action cannot be rejected.")
            a.status = "rejected"
            a.decided_by = audit.OWNER
            a.decided_at = _now()
            a.decision_notes = (reason or "").strip() or None
            audit.record(session, "action", a.id, "action.rejected", {"reason": a.decision_notes})
            return _to_dict(a)


# Execution

def _executable_from(a: ActionExecution) -> bool:
    if a.status == "approved":
        return True
    if a.status == "proposed":
        return not a.requires_approval
    if a.status == "failed":
        # Retry only if the original gate was passed (approved or no approval needed).
        return (not a.requires_approval) or a.decided_at is not None
    return False


def execute(workspace_id: int, action_id: int):
    definition = None

    # 1. Gate checks + atomic claim
    with ops.SessionLocal() as session:
        with session.begin():
            a = _get(session, workspace_id, action_id)
            if a.status == "completed":
                return _to_dict(a)  # never re-run a completed action
            if a.status == "awaiting_approval":
                raise ConflictError("This action requires owner approval before it can run.")
            if a.status == "executing":
                raise ConflictError("This action is already executing.")
            if not _executable_from(a):
                raise ConflictError(f"A {a.status} action cannot be executed.")
            if a.status == "failed" and a.attempts >= MAX_ATTEMPTS:
                raise ConflictError(f"Retry limit reached ({MAX_ATTEMPTS} attempts).")

            definition = _definition(a.action_name)
            if definition.permission != a.permission or definition.provider != a.provider:
                raise ConflictError("Action definition changed since proposal; propose it again.")
            params = _validate_input(definition, json.loads(a.input))

            # Autonomy policy is re-checked at execution time (it may have
            # changed since the proposal). Owner approval satisfies
            # approval_required; restricted always blocks agent actions.
            if policy.is_agent(a.initiated_by):
                mode = policy.effective_mode(session, workspace_id, definition)
                if mode == "restricted":
                    audit.record(session, "action", a.id, "action.blocked",
                                 {"reason": "Restricted by policy."}, actor="policy")
                    session.commit()
                    raise PermissionDeniedError("Agents are restricted from running this action.")
                if mode != "autonomous" and a.decided_at is None:
                    a.requires_approval = True
                    a.status = "awaiting_approval"
                    audit.record(session, "action", a.id, "action.approval_required",
                                 {"reason": "Policy now requires owner approval."}, actor="policy")
                    session.commit()
                    raise ConflictError("This action now requires owner approval before it can run.")

            try:
                manager.require_permission(session, workspace_id, a.provider, a.permission)
            except PermissionDeniedError as exc:
                audit.record(session, "action", a.id, "action.blocked", {"reason": str(exc)})
                session.commit()
                raise

            previous_status = a.status
            claimed = session.execute(
                update(ActionExecution)
                .where(ActionExecution.id == a.id, ActionExecution.status == previous_status)
                .values(status="executing", attempts=ActionExecution.attempts + 1,
                        started_at=_now(), error=None)
            ).rowcount
            if claimed != 1:
                raise ConflictError("This action is already being executed.")
            idempotency_key = a.idempotency_key
            provider = a.provider

    # 2. Call the connector (outside the claim transaction)
    try:
        with ops.SessionLocal() as session:
            conn = manager.require_permission(session, workspace_id, provider, definition.permission)
            connector = manager.build_connector(session, workspace_id, conn)
        outcome = definition.execute(
            connector, definition.permission, definition.operation, params, idempotency_key
        )
        if not outcome.ok:
            ok, error = False, outcome.error or "The integration reported a failure."
        elif not outcome.verified:
            ok, error = False, "The integration did not confirm the result; not marked as completed."
        else:
            ok, error = True, None
        result = {"external_id": outcome.external_id, "data": outcome.data} if ok else None
    except Exception as exc:
        logger.exception("Action %s failed", action_id)
        ok, error, result = False, f"Execution error ({type(exc).__name__}).", None

    # 3. Persist the verified outcome
    with ops.SessionLocal() as session:
        with session.begin():
            a = _get(session, workspace_id, action_id)
            a.status = "completed" if ok else "failed"
            a.result = json.dumps(result, default=str) if result is not None else None
            a.error = error
            a.completed_at = _now() if ok else None
            audit.record(session, "action", a.id,
                         "action.completed" if ok else "action.failed",
                         {"attempt": a.attempts, "error": error,
                          "external_id": (result or {}).get("external_id")},
                         actor=a.initiated_by if a.decided_at is None else audit.OWNER)
            if ok and definition.on_success is not None:
                # Same transaction: the record of success and its side effect
                # (e.g. conversation history) commit together.
                try:
                    with session.begin_nested():
                        definition.on_success(session, a, result)
                except Exception as exc:
                    logger.exception("Post-success hook failed for action %s", action_id)
                    audit.record(session, "action", a.id, "action.followup_failed",
                                 {"error": type(exc).__name__})
            return _to_dict(a)


# Queries

def get_action(workspace_id: int, action_id: int):
    with ops.SessionLocal() as session:
        return _to_dict(_get(session, workspace_id, action_id))


def list_actions(workspace_id: int, status: str | None = None, limit: int = 100):
    if status is not None and status not in STATUSES:
        raise InvalidReferenceError(f"Unknown action status: {status}")
    with ops.SessionLocal() as session:
        query = select(ActionExecution).where(ActionExecution.workspace_id == workspace_id)
        if status:
            query = query.where(ActionExecution.status == status)
        rows = session.scalars(query.order_by(ActionExecution.id.desc()).limit(limit)).all()
        return [_to_dict(a) for a in rows]
