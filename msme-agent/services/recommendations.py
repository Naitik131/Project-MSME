"""Deterministic recommendation engine and owner approval workflow.

Recommendations are derived ONLY from stored records:
  * open business events (with their source messages), and
  * active customer "commitment" memories.

Every recommendation separates confirmed facts (copied from records)
from the inference that motivated it, and keeps links to the source
customer, conversation, event/memory and message.

Safety: approving a recommendation only creates an internal follow-up
task. Nothing is sent, confirmed, paid, or changed in inventory.
"""
import json
from datetime import date, datetime, timezone

from sqlalchemy import select

from database import operations as ops
from database.models import (
    BusinessEvent,
    CustomerMemory,
    FollowUpTask,
    Message,
    Recommendation,
)
from services import audit
from services.errors import ConflictError, InvalidReferenceError, NotFoundError
from services.tasks import PRIORITIES, create_task_in_session, task_to_dict, today

STATUSES = ("pending", "approved", "rejected", "deferred")
OPEN_STATUSES = ("pending", "deferred")

# Days after an answered enquiry/quotation before suggesting a follow-up.
FOLLOW_UP_AFTER_DAYS = 3

RECOMMENDATION_TYPES = {
    "respond_to_enquiry": "Reply to product enquiry",
    "follow_up_enquiry": "Follow up on enquiry",
    "send_quotation": "Send requested quotation",
    "follow_up_quotation": "Follow up on quotation",
    "review_order_confirmation": "Review order confirmation",
    "review_order_modification": "Review order change",
    "check_payment_commitment": "Check payment commitment",
    "verify_payment": "Verify reported payment",
    "review_delivery_update": "Review delivery update",
    "resolve_complaint": "Resolve complaint",
    "scheduled_follow_up": "Scheduled follow-up",
    "follow_up_commitment": "Follow up on customer commitment",
    "check_inventory": "Verify stock manually",  # raised by the enquiry agent
}


def _utc(ts):
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _now():
    return datetime.now(timezone.utc)


# Serialisation

def recommendation_to_dict(rec, include_task=True):
    task = rec.task if include_task else None
    return {
        "id": rec.id,
        "title": rec.title,
        "description": rec.description,
        "recommendation_type": rec.recommendation_type,
        "priority": rec.priority,
        "status": rec.status,
        "customer_id": rec.customer_id,
        "conversation_id": rec.conversation_id,
        "business_event_id": rec.business_event_id,
        "memory_id": rec.memory_id,
        "source_message_id": rec.source_message_id,
        "evidence": json.loads(rec.evidence or "{}"),
        "decided_by": rec.decided_by,
        "decided_at": rec.decided_at,
        "decision_notes": rec.decision_notes,
        "deferred_until": rec.deferred_until,
        "task_id": task.id if task else None,
        "task_status": task.status if task else None,
        "created_at": rec.created_at,
        "updated_at": rec.updated_at,
    }


# Rules

def _product(details):
    product = details.get("product")
    return product.strip() if isinstance(product, str) and product.strip() else None


def _facts_from_event(event, details, message):
    facts = [
        {"label": "Event", "value": event.title},
        {"label": "Event type", "value": event.event_type},
    ]
    if _product(details):
        facts.append({"label": "Product", "value": _product(details)})
    if details.get("quantity") is not None:
        unit = f" {details['unit']}" if details.get("unit") else ""
        facts.append({"label": "Quantity", "value": f"{details['quantity']}{unit}"})
    if details.get("amount") is not None:
        currency = f"{details['currency']} " if details.get("currency") else ""
        facts.append({"label": "Amount", "value": f"{currency}{details['amount']}"})
    if details.get("date"):
        facts.append({"label": "Stated date", "value": details["date"]})
    if message is not None and message.created_at:
        facts.append({
            "label": "Message received",
            "value": _utc(message.created_at).strftime("%Y-%m-%d %H:%M UTC"),
        })
    return facts


def _later_context(session, event):
    """What happened in the same conversation after the event's message."""
    later_types = set(session.scalars(
        select(BusinessEvent.event_type).where(
            BusinessEvent.conversation_id == event.conversation_id,
            BusinessEvent.source_message_id > event.source_message_id,
        )
    ).all())
    replied = session.scalar(
        select(Message.id).where(
            Message.conversation_id == event.conversation_id,
            Message.id > event.source_message_id,
            Message.direction == "outbound",
        ).limit(1)
    ) is not None
    return later_types, replied


def _rule_for_event(event, details, message, later_types, replied, now):
    """Return (type, priority, title, description, inference) or None."""
    product = _product(details)
    about = f" about {product}" if product else ""
    age_days = None
    if message is not None and message.created_at:
        age_days = (now - _utc(message.created_at)).days

    t = event.event_type

    if t in ("product_enquiry", "quotation_request"):
        if "order_confirmation" in later_types:
            return None  # superseded by a confirmed order in this conversation
        quotation = t == "quotation_request"
        if not replied:
            if quotation:
                return ("send_quotation", "high",
                        f"Send the requested quotation{about}",
                        f"The customer asked for a quotation{about}. "
                        "Prepare and send it yourself after checking stock and price.",
                        "No reply from the business is recorded after this request.")
            return ("respond_to_enquiry", "high",
                    f"Reply to product enquiry{about}",
                    f"The customer enquired{about}. Reply with availability and pricing "
                    "after checking your records.",
                    "No reply from the business is recorded after this enquiry.")
        if age_days is not None and age_days >= FOLLOW_UP_AFTER_DAYS and not (
            later_types & {"quotation_request", "order_modification"}
        ):
            kind = "quotation" if quotation else "enquiry"
            return (f"follow_up_{kind}", "medium",
                    f"Follow up on {kind}{about}",
                    f"The {kind}{about} was answered {age_days} days ago with no "
                    "confirmed order since. Consider checking whether the customer "
                    "is still interested.",
                    f"Suggested follow-up only: an {kind} is not an order, and no "
                    "order confirmation has been recorded.")
        return None

    if t == "order_confirmation":
        return ("review_order_confirmation", "high",
                f"Review order confirmation{about}",
                "The customer stated an order confirmation. No order is created "
                "automatically. Verify the details with the customer and record "
                "the order yourself.",
                "Based on the customer's message; the order has not been recorded "
                "in the system.")

    if t == "order_modification":
        return ("review_order_modification", "high",
                f"Review requested order change{about}",
                "The customer asked to change an order. Nothing has been changed "
                "automatically. Review and apply the change yourself if appropriate.",
                "Based on the customer's message; no order was modified.")

    if t == "payment_commitment":
        if "payment_received" in later_types:
            return None
        when = f" ({details['date']})" if details.get("date") else ""
        return ("check_payment_commitment", "medium",
                f"Check payment commitment{when}",
                f"The customer committed to pay{when}. Check whether the payment "
                "arrives.",
                "This is a promise to pay. No payment has been recorded as received.")

    if t == "payment_received":
        return ("verify_payment", "medium",
                "Verify reported payment",
                "A payment was reported in the conversation. Verify it against "
                "your bank or accounts before recording it.",
                "Reported in a message only; the payment has not been verified or "
                "recorded by the system.")

    if t == "delivery_update":
        return ("review_delivery_update", "medium",
                f"Review delivery update{about}",
                "A delivery update was recorded in the conversation. Check whether "
                "any action is needed.",
                "Based on the conversation message; delivery status was not changed.")

    if t == "customer_complaint":
        return ("resolve_complaint", "high",
                f"Resolve customer complaint{about}",
                "The customer raised a complaint. Review it and respond personally.",
                "Complaints are flagged for the owner's attention.")

    if t == "follow_up":
        when = f" ({details['date']})" if details.get("date") else ""
        return ("scheduled_follow_up", "medium",
                f"Follow-up mentioned in conversation{when}",
                f"A follow-up was mentioned{when}. Make sure it happens.",
                "Based on a follow-up mentioned in the conversation.")

    return None  # "other" and unknown types: no recommendation


def _issue_key(customer_id, rec_type, product, conversation_id):
    product_key = (product or "").strip().lower()
    return f"{customer_id}|{rec_type}|{product_key}|{conversation_id or ''}"[:200]


def _add_recommendation(session, existing_issue_keys, **fields):
    if fields["issue_key"] in existing_issue_keys:
        return None
    rec = Recommendation(status="pending", **fields)
    session.add(rec)
    existing_issue_keys.add(fields["issue_key"])
    return rec


def generate_recommendations(customer_id=None, now=None):
    """Create recommendations for new evidence. Idempotent; no AI calls.

    Returns {"created": [recommendation dicts], "skipped_duplicates": n}.
    """
    now = now or _now()
    created = []
    skipped = 0

    with ops.SessionLocal() as session:
        with session.begin():
            used_keys = set(session.scalars(select(Recommendation.dedupe_key)).all())
            open_issue_keys = set(session.scalars(
                select(Recommendation.issue_key).where(
                    Recommendation.status.in_(OPEN_STATUSES)
                )
            ).all())

            # 1. Open business events
            query = select(BusinessEvent).where(BusinessEvent.status == "open")
            if customer_id is not None:
                query = query.where(BusinessEvent.customer_id == customer_id)

            for event in session.scalars(query.order_by(BusinessEvent.id)).all():
                dedupe_key = f"event:{event.id}"
                if dedupe_key in used_keys:
                    continue

                details = json.loads(event.details or "{}")
                message = session.get(Message, event.source_message_id)
                later_types, replied = _later_context(session, event)
                rule = _rule_for_event(event, details, message, later_types, replied, now)
                if rule is None:
                    continue

                rec_type, priority, title, description, inference = rule
                rec = _add_recommendation(
                    session, open_issue_keys,
                    customer_id=event.customer_id,
                    conversation_id=event.conversation_id,
                    business_event_id=event.id,
                    source_message_id=event.source_message_id,
                    dedupe_key=dedupe_key,
                    issue_key=_issue_key(event.customer_id, rec_type,
                                         _product(details), event.conversation_id),
                    recommendation_type=rec_type,
                    title=title[:200],
                    description=description,
                    priority=priority,
                    evidence=json.dumps({
                        "basis": "business_event",
                        "facts": _facts_from_event(event, details, message),
                        "source_quote": details.get("evidence"),
                        "source_message_excerpt": (message.content[:300] if message else None),
                        "inference": inference,
                        "extraction_confidence": event.confidence,
                    }),
                )
                if rec is None:
                    skipped += 1
                    continue
                used_keys.add(dedupe_key)
                created.append(rec)

            # 2. Active commitment memories ("customer will confirm tomorrow")
            mquery = select(CustomerMemory).where(
                CustomerMemory.status == "active",
                CustomerMemory.memory_type == "commitment",
            )
            if customer_id is not None:
                mquery = mquery.where(CustomerMemory.customer_id == customer_id)

            for memory in session.scalars(mquery.order_by(CustomerMemory.id)).all():
                dedupe_key = f"memory:{memory.id}"
                if dedupe_key in used_keys:
                    continue

                # Skip if an order confirmation was recorded after the commitment.
                later_order = None
                if memory.source_message_id is not None:
                    later_order = session.scalar(
                        select(BusinessEvent.id).where(
                            BusinessEvent.customer_id == memory.customer_id,
                            BusinessEvent.event_type == "order_confirmation",
                            BusinessEvent.source_message_id > memory.source_message_id,
                        ).limit(1)
                    )
                if later_order is not None:
                    continue

                conversation_id = memory.conversation_id
                if conversation_id is None and memory.source_message_id is not None:
                    source = session.get(Message, memory.source_message_id)
                    conversation_id = source.conversation_id if source else None

                message = (
                    session.get(Message, memory.source_message_id)
                    if memory.source_message_id is not None else None
                )
                rec = _add_recommendation(
                    session, open_issue_keys,
                    customer_id=memory.customer_id,
                    conversation_id=conversation_id,
                    business_event_id=None,
                    memory_id=memory.id,
                    source_message_id=memory.source_message_id,
                    dedupe_key=dedupe_key,
                    issue_key=f"{memory.customer_id}|follow_up_commitment|memory:{memory.id}",
                    recommendation_type="follow_up_commitment",
                    title="Follow up on customer commitment",
                    description=f"Recorded commitment: “{memory.content.strip().rstrip('.')}”. "
                                "Check whether it has been fulfilled.",
                    priority="medium",
                    evidence=json.dumps({
                        "basis": "customer_memory",
                        "facts": [
                            {"label": "Customer memory", "value": memory.content},
                            {"label": "Memory type", "value": "commitment"},
                        ],
                        "source_quote": None,
                        "source_message_excerpt": (message.content[:300] if message else None),
                        "inference": "No later order confirmation is recorded for this "
                                     "customer. The commitment may still be outstanding.",
                        "extraction_confidence": memory.confidence,
                    }),
                )
                if rec is None:
                    skipped += 1
                    continue
                used_keys.add(dedupe_key)
                created.append(rec)

            session.flush()
            result = [recommendation_to_dict(r) for r in created]

    return {"created": result, "skipped_duplicates": skipped}


# Queries

def _get(session, recommendation_id):
    rec = session.get(Recommendation, recommendation_id)
    if rec is None:
        raise NotFoundError(f"Recommendation {recommendation_id} not found.")
    return rec


def get_recommendation(recommendation_id):
    with ops.SessionLocal() as session:
        return recommendation_to_dict(_get(session, recommendation_id))


def list_recommendations(
    status=None,
    recommendation_type=None,
    customer_id=None,
    priority=None,
    limit=200,
):
    if status is not None and status not in STATUSES:
        raise InvalidReferenceError(f"Unknown recommendation status: {status}")
    if recommendation_type is not None and recommendation_type not in RECOMMENDATION_TYPES:
        raise InvalidReferenceError(f"Unknown recommendation type: {recommendation_type}")
    if priority is not None and priority not in PRIORITIES:
        raise InvalidReferenceError(f"Unknown priority: {priority}")

    with ops.SessionLocal() as session:
        query = select(Recommendation)
        if status:
            query = query.where(Recommendation.status == status)
        if recommendation_type:
            query = query.where(Recommendation.recommendation_type == recommendation_type)
        if customer_id is not None:
            query = query.where(Recommendation.customer_id == customer_id)
        if priority:
            query = query.where(Recommendation.priority == priority)
        rows = session.scalars(query.order_by(Recommendation.id.desc()).limit(limit)).all()
        return [recommendation_to_dict(r) for r in rows]


def recommendation_counts():
    with ops.SessionLocal() as session:
        rows = session.execute(select(Recommendation.status)).scalars().all()
        return {
            "pending_recommendations": rows.count("pending"),
            "deferred_recommendations": rows.count("deferred"),
        }


# Approval workflow

def _decide(rec, status, notes):
    rec.status = status
    rec.decided_by = audit.OWNER
    rec.decided_at = _now()
    rec.decision_notes = (notes or "").strip() or None


def approve(
    recommendation_id,
    notes=None,
    create_task=True,
    due_date=None,
    task_title=None,
    task_priority=None,
):
    """Approve. Optionally create ONE linked follow-up task (idempotent)."""
    with ops.SessionLocal() as session:
        with session.begin():
            rec = _get(session, recommendation_id)
            task_created = False

            if rec.status == "rejected":
                raise ConflictError(
                    "This recommendation was rejected and cannot be approved. "
                    "Create a task manually if follow-up is needed."
                )

            if rec.status != "approved":
                previous = rec.status
                _decide(rec, "approved", notes)
                rec.deferred_until = None
                audit.record(session, "recommendation", rec.id, "recommendation.approved", {
                    "previous_status": previous,
                    "notes": rec.decision_notes,
                    "create_task": create_task,
                })

            existing_task = session.scalar(
                select(FollowUpTask).where(FollowUpTask.recommendation_id == rec.id)
            )
            if create_task and existing_task is None:
                create_task_in_session(
                    session,
                    title=task_title or rec.title,
                    customer_id=rec.customer_id,
                    description=rec.description,
                    conversation_id=rec.conversation_id,
                    due_date=due_date,
                    priority=task_priority or rec.priority,
                    recommendation_id=rec.id,
                    audit_details={"source": "recommendation_approval"},
                )
                task_created = True

        session.refresh(rec)
        result = recommendation_to_dict(rec)
        result["task_created"] = task_created
        if rec.task is not None:
            result["task"] = task_to_dict(rec.task)
        return result


def reject(recommendation_id, reason=None):
    with ops.SessionLocal() as session:
        with session.begin():
            rec = _get(session, recommendation_id)
            if rec.status == "approved":
                raise ConflictError("An approved recommendation cannot be rejected.")
            if rec.status != "rejected":
                previous = rec.status
                _decide(rec, "rejected", reason)
                rec.deferred_until = None
                audit.record(session, "recommendation", rec.id, "recommendation.rejected", {
                    "previous_status": previous,
                    "reason": rec.decision_notes,
                })
        session.refresh(rec)
        return recommendation_to_dict(rec)


def defer(recommendation_id, notes=None, deferred_until: date | None = None):
    if deferred_until is not None and deferred_until <= today():
        raise InvalidReferenceError("deferred_until must be a future date.")

    with ops.SessionLocal() as session:
        with session.begin():
            rec = _get(session, recommendation_id)
            if rec.status in ("approved", "rejected"):
                raise ConflictError(f"An {rec.status} recommendation cannot be deferred.")
            previous = rec.status
            _decide(rec, "deferred", notes)
            rec.deferred_until = deferred_until
            audit.record(session, "recommendation", rec.id, "recommendation.deferred", {
                "previous_status": previous,
                "notes": rec.decision_notes,
                "deferred_until": deferred_until,
            })
        session.refresh(rec)
        return recommendation_to_dict(rec)

