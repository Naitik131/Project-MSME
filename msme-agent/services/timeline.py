"""Unified customer activity timeline.

Built on read from existing tables (conversations, messages, business
events, customer memories, conversation summaries). Nothing is copied
into new tables. Every item keeps its source references.
"""
from datetime import datetime, timezone

from database import operations as ops


class CustomerNotFoundError(LookupError):
    pass


ITEM_TYPES = (
    "conversation_started",
    "message",
    "business_event",
    "memory",
    "conversation_summary",
)

_PREVIEW = 200


def _aware(ts):
    if ts is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)  # SQLite stores naive UTC
    return ts


def _preview(text):
    text = text or ""
    return text if len(text) <= _PREVIEW else text[:_PREVIEW] + "..."


def _item(item_type, timestamp, title, description="", **refs):
    return {
        "item_type": item_type,
        "timestamp": _aware(timestamp),
        "title": title,
        "description": description,
        "conversation_id": refs.get("conversation_id"),
        "message_id": refs.get("message_id"),
        "event_id": refs.get("event_id"),
        "memory_id": refs.get("memory_id"),
        "metadata": refs.get("metadata", {}),
    }


def build_customer_timeline(
    customer_id,
    include_messages=True,
    item_types=None,
    limit=200,
):
    """Return the customer's activity in chronological order.

    limit keeps the most recent N items (still returned oldest first).
    """
    if ops.get_customer(customer_id) is None:
        raise CustomerNotFoundError(f"Customer {customer_id} not found.")

    records = ops.get_customer_timeline_records(customer_id)
    items = []

    for c in records["conversations"]:
        items.append(_item(
            "conversation_started", c["created_at"],
            f"Conversation started ({c['channel']})",
            conversation_id=c["id"],
        ))

    if include_messages:
        for m in records["messages"]:
            who = "Customer" if m["direction"] == "inbound" else "Business"
            items.append(_item(
                "message", m["created_at"],
                f"{who} message",
                _preview(m["content"]),
                conversation_id=m["conversation_id"],
                message_id=m["id"],
                metadata={"direction": m["direction"]},
            ))

    for e in ops.get_customer_events(customer_id):
        items.append(_item(
            "business_event", e["created_at"],
            e["title"],
            e["event_type"],
            conversation_id=e["conversation_id"],
            message_id=e["source_message_id"],
            event_id=e["id"],
            metadata={
                "event_type": e["event_type"],
                "status": e["status"],
                "confidence": e["confidence"],
                "details": e["details"],
            },
        ))

    for mem in ops.get_customer_memory_history(customer_id):
        items.append(_item(
            "memory", mem["created_at"],
            f"Customer {mem['type']} recorded",
            mem["content"],
            conversation_id=mem["conversation_id"],
            message_id=mem["source_message_id"],
            memory_id=mem["id"],
            metadata={
                "memory_type": mem["type"],
                "status": mem["status"],
                "confidence": mem["confidence"],
                "superseded_by_id": mem["superseded_by_id"],
            },
        ))

    for s in records["summaries"]:
        items.append(_item(
            "conversation_summary", s["updated_at"],
            "Conversation summary updated",
            _preview(s["summary"]),
            conversation_id=s["conversation_id"],
            message_id=s["last_message_id"],
        ))

    if item_types:
        wanted = set(item_types)
        items = [i for i in items if i["item_type"] in wanted]

    # Stable chronological order; ties broken by type then id refs.
    items.sort(key=lambda i: (
        i["timestamp"],
        ITEM_TYPES.index(i["item_type"]),
        i["message_id"] or 0,
        i["event_id"] or i["memory_id"] or 0,
    ))

    if limit is not None and len(items) > limit:
        items = items[-limit:]

    return items
