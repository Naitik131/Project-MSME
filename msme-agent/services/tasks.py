"""Follow-up task management (owner-controlled, internal only).

Tasks are reminders for the owner. Completing a task never sends a
message, confirms an order, records a payment or changes inventory.
"""
from datetime import datetime, timezone

from sqlalchemy import case, select

from database import operations as ops
from database.models import (
    BusinessEvent,
    Conversation,
    Customer,
    FollowUpTask,
    Recommendation,
)
from services import audit
from services.errors import ConflictError, InvalidReferenceError, NotFoundError

TASK_STATUSES = ("open", "in_progress", "completed", "cancelled")
ACTIVE_STATUSES = ("open", "in_progress")
PRIORITIES = ("high", "medium", "low")
EDITABLE_FIELDS = {"title", "description", "due_date", "priority", "conversation_id"}


def today():
    """Business 'today' (UTC). Patched in tests."""
    return datetime.now(timezone.utc).date()


def task_to_dict(task, today_=None):
    today_ = today_ or today()
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description or "",
        "customer_id": task.customer_id,
        "conversation_id": task.conversation_id,
        "recommendation_id": task.recommendation_id,
        "due_date": task.due_date,
        "priority": task.priority,
        "status": task.status,
        "is_overdue": bool(
            task.due_date
            and task.status in ACTIVE_STATUSES
            and task.due_date < today_
        ),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "completed_at": task.completed_at,
    }


# Validation helpers (session-scoped)

def _clean_title(title):
    title = (title or "").strip()
    if not title:
        raise InvalidReferenceError("Task title is required.")
    if len(title) > 200:
        raise InvalidReferenceError("Task title must be at most 200 characters.")
    return title


def _check_priority(priority):
    if priority not in PRIORITIES:
        raise InvalidReferenceError(
            f"Priority must be one of {', '.join(PRIORITIES)}."
        )
    return priority


def _check_customer(session, customer_id):
    if session.get(Customer, customer_id) is None:
        raise InvalidReferenceError(f"Customer {customer_id} does not exist.")


def _check_conversation(session, conversation_id, customer_id):
    if conversation_id is None:
        return
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise InvalidReferenceError(
            f"Conversation {conversation_id} does not exist."
        )
    if conversation.customer_id not in (None, customer_id):
        raise InvalidReferenceError(
            f"Conversation {conversation_id} belongs to another customer."
        )


def create_task_in_session(
    session,
    title,
    customer_id,
    description="",
    conversation_id=None,
    due_date=None,
    priority="medium",
    recommendation_id=None,
    audit_details=None,
):
    title = _clean_title(title)
    _check_priority(priority)
    _check_customer(session, customer_id)
    _check_conversation(session, conversation_id, customer_id)

    if recommendation_id is not None:
        recommendation = session.get(Recommendation, recommendation_id)
        if recommendation is None:
            raise InvalidReferenceError(
                f"Recommendation {recommendation_id} does not exist."
            )
        if recommendation.customer_id != customer_id:
            raise InvalidReferenceError(
                "Recommendation belongs to another customer."
            )
        existing = session.scalar(
            select(FollowUpTask).where(
                FollowUpTask.recommendation_id == recommendation_id
            )
        )
        if existing is not None:
            raise ConflictError(
                f"Recommendation {recommendation_id} already has task {existing.id}."
            )

    task = FollowUpTask(
        title=title,
        description=(description or "").strip(),
        customer_id=customer_id,
        conversation_id=conversation_id,
        recommendation_id=recommendation_id,
        due_date=due_date,
        priority=priority,
        status="open",
    )
    session.add(task)
    session.flush()

    audit.record(session, "task", task.id, "task.created", {
        "title": task.title,
        "customer_id": customer_id,
        "conversation_id": conversation_id,
        "recommendation_id": recommendation_id,
        "due_date": due_date,
        "priority": priority,
        **(audit_details or {}),
    })
    return task


def _get_task(session, task_id):
    task = session.get(FollowUpTask, task_id)
    if task is None:
        raise NotFoundError(f"Task {task_id} not found.")
    return task


# Public API

def create_task(**fields):
    with ops.SessionLocal() as session:
        with session.begin():
            task = create_task_in_session(session, **fields)
        session.refresh(task)
        return task_to_dict(task)


def get_task(task_id):
    with ops.SessionLocal() as session:
        return task_to_dict(_get_task(session, task_id))


def list_tasks(
    status=None,
    priority=None,
    customer_id=None,
    overdue=None,
    limit=200,
):
    if status is not None and status not in TASK_STATUSES:
        raise InvalidReferenceError(f"Unknown task status: {status}")
    if priority is not None:
        _check_priority(priority)

    today_ = today()
    with ops.SessionLocal() as session:
        query = select(FollowUpTask)
        if status:
            query = query.where(FollowUpTask.status == status)
        if priority:
            query = query.where(FollowUpTask.priority == priority)
        if customer_id is not None:
            query = query.where(FollowUpTask.customer_id == customer_id)
        if overdue:
            query = query.where(
                FollowUpTask.status.in_(ACTIVE_STATUSES),
                FollowUpTask.due_date.is_not(None),
                FollowUpTask.due_date < today_,
            )

        priority_rank = case(
            {"high": 0, "medium": 1, "low": 2},
            value=FollowUpTask.priority,
            else_=3,
        )
        query = query.order_by(
            FollowUpTask.due_date.is_(None),  # dated tasks first
            FollowUpTask.due_date.asc(),
            priority_rank,
            FollowUpTask.id.desc(),
        ).limit(limit)

        return [task_to_dict(t, today_) for t in session.scalars(query).all()]


def update_task(task_id, changes):
    """Edit details of an active task. `changes` holds only provided fields."""
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise InvalidReferenceError(f"Fields cannot be edited: {sorted(unknown)}")

    with ops.SessionLocal() as session:
        with session.begin():
            task = _get_task(session, task_id)
            if task.status not in ACTIVE_STATUSES:
                raise ConflictError(f"A {task.status} task cannot be edited.")

            if "title" in changes:
                changes["title"] = _clean_title(changes["title"])
            if "priority" in changes:
                _check_priority(changes["priority"])
            if "conversation_id" in changes:
                _check_conversation(session, changes["conversation_id"], task.customer_id)
            if "description" in changes:
                changes["description"] = (changes["description"] or "").strip()

            diff = {}
            for field, value in changes.items():
                old = getattr(task, field)
                if old != value:
                    diff[field] = {"from": old, "to": value}
                    setattr(task, field, value)

            if diff:
                audit.record(session, "task", task.id, "task.updated", {"changes": diff})

        session.refresh(task)
        return task_to_dict(task)


def start_task(task_id):
    with ops.SessionLocal() as session:
        with session.begin():
            task = _get_task(session, task_id)
            if task.status == "open":
                task.status = "in_progress"
                audit.record(session, "task", task.id, "task.updated", {
                    "changes": {"status": {"from": "open", "to": "in_progress"}}
                })
            elif task.status != "in_progress":
                raise ConflictError(f"A {task.status} task cannot be started.")
        session.refresh(task)
        return task_to_dict(task)


def complete_task(task_id, notes=None):
    with ops.SessionLocal() as session:
        with session.begin():
            task = _get_task(session, task_id)
            if task.status == "completed":
                pass  # idempotent
            elif task.status == "cancelled":
                raise ConflictError("A cancelled task cannot be completed.")
            else:
                previous = task.status
                task.status = "completed"
                task.completed_at = datetime.now(timezone.utc)

                # Completing the follow-up resolves the underlying event, so
                # no new recommendation is generated for it. This only
                # changes the internal event status; nothing external happens.
                resolved_event_id = None
                recommendation = task.recommendation
                if recommendation and recommendation.business_event_id:
                    event = session.get(BusinessEvent, recommendation.business_event_id)
                    if event is not None and event.status == "open":
                        event.status = "resolved"
                        resolved_event_id = event.id

                audit.record(session, "task", task.id, "task.completed", {
                    "previous_status": previous,
                    "notes": notes,
                    "resolved_business_event_id": resolved_event_id,
                })
        session.refresh(task)
        return task_to_dict(task)


def cancel_task(task_id, reason=None):
    with ops.SessionLocal() as session:
        with session.begin():
            task = _get_task(session, task_id)
            if task.status == "cancelled":
                pass  # idempotent
            elif task.status == "completed":
                raise ConflictError("A completed task cannot be cancelled.")
            else:
                previous = task.status
                task.status = "cancelled"
                audit.record(session, "task", task.id, "task.cancelled", {
                    "previous_status": previous,
                    "reason": reason,
                })
        session.refresh(task)
        return task_to_dict(task)


def task_counts():
    today_ = today()
    with ops.SessionLocal() as session:
        active = session.scalars(
            select(FollowUpTask).where(FollowUpTask.status.in_(ACTIVE_STATUSES))
        ).all()
        return {
            "open_tasks": len(active),
            "overdue_tasks": sum(
                1 for t in active if t.due_date and t.due_date < today_
            ),
            "due_today_tasks": sum(1 for t in active if t.due_date == today_),
        }

