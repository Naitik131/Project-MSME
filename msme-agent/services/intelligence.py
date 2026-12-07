"""Intelligence processing pipeline.

Processes new messages of one conversation through three independent
components:

    summary  -> conversation summary (ConversationSummary)
    memory   -> customer memory extraction + consolidation (CustomerMemory)
    events   -> business event extraction (BusinessEvent)

Each component keeps its own cursor (last processed message id) in
IntelligenceProcessingState, so:
  * already-processed messages are never re-sent to Gemini,
  * a failure in one component does not block or roll back the others,
  * a failed component retries the same messages on the next run.

Messages are processed in batches (one Gemini call per component per
batch, never one call per message). Messages themselves are never
modified, so an AI failure cannot lose stored messages.

This module never sends messages and never changes orders or payments.
"""
import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import Callable

from database import operations as ops

logger = logging.getLogger("msme.intelligence")

COMPONENTS = ("summary", "memory", "events")
DEFAULT_BATCH_SIZE = 50

# Messages that carry no business information. Kept deliberately small:
# words like "ok"/"yes" can confirm an order, so they are NOT trivial.
_TRIVIAL = {
    "hi", "hello", "hey", "hii", "namaste",
    "good morning", "good afternoon", "good evening", "good night",
    "thanks", "thank you", "thank you so much", "thx", "ty",
    "bye", "goodbye",
}


class ConversationNotFoundError(LookupError):
    pass


class InvalidMessageReferenceError(ValueError):
    pass


class ProcessingInProgressError(RuntimeError):
    pass


class AIConfigurationError(RuntimeError):
    pass


@dataclass
class IntelligenceComponents:
    """AI functions used by the pipeline. Injected so tests can mock them."""

    summarize: Callable            # (previous_summary, messages) -> str
    extract_memories: Callable     # (messages) -> list[MemoryFact]
    consolidate_memories: Callable  # (customer_id, new_memories) -> list[dict]
    apply_memory_decisions: Callable  # (customer_id, conv_id, memories, decisions)
    extract_events: Callable       # (messages) -> list[BusinessEventFact]


def default_components():
    """Real Gemini-backed components. Imported lazily."""
    from dotenv import load_dotenv

    load_dotenv()
    if not os.getenv("GOOGLE_API_KEY"):
        raise AIConfigurationError("GOOGLE_API_KEY is not configured.")

    from agent.memory import generate_summary
    from agent.customer_memory import (
        extract_customer_memories,
        consolidate_customer_memories,
        execute_memory_decisions,
    )
    from agent.business_event import extract_business_events

    return IntelligenceComponents(
        summarize=generate_summary,
        extract_memories=extract_customer_memories,
        consolidate_memories=consolidate_customer_memories,
        apply_memory_decisions=execute_memory_decisions,
        extract_events=extract_business_events,
    )


# Per-conversation locks prevent concurrent processing of the same
# conversation within this process (sufficient for a SQLite monolith).
_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(conversation_id):
    with _locks_guard:
        return _locks.setdefault(conversation_id, threading.Lock())


def _is_trivial(content):
    text = re.sub(r"[^\w\s]", "", (content or "").lower()).strip()
    return not text or text in _TRIVIAL


def _all_trivial(messages):
    return all(_is_trivial(m["content"]) for m in messages)


# Cursors

def _summary_cursor(conversation_id):
    summary = ops.get_conversation_summary(conversation_id)
    return (summary or {}).get("last_message_id") or 0


def _component_cursor(conversation_id, component):
    state = ops.get_processing_state(conversation_id, component)
    if state is not None:
        return state["last_message_id"] or 0

    if component == "memory":
        # The legacy pipeline extracted memories for exactly the messages
        # it summarised, so start where the summary left off.
        return _summary_cursor(conversation_id)

    return 0  # events: backfill history


# Component steps. Each returns a result dict and raises on failure.

def _result(status, messages=None, has_more=False, **extra):
    messages = messages or []
    return {
        "status": status,
        "messages_processed": len(messages),
        "last_message_id": messages[-1]["id"] if messages else None,
        "has_more": has_more,
        "error": None,
        **extra,
    }


def _has_more(conversation_id, messages, batch_size):
    return (
        len(messages) == batch_size
        and ops.get_latest_message_id(conversation_id) > messages[-1]["id"]
    )


def _run_summary(conversation_id, components, batch_size, **_):
    # Summary cursor lives in ConversationSummary.last_message_id.
    existing = ops.get_conversation_summary(conversation_id) or {}
    cursor = existing.get("last_message_id") or 0
    messages = ops.get_messages_after(conversation_id, cursor, batch_size)

    if not messages:
        return _result("up_to_date")

    previous = existing.get("summary") or ""

    if _all_trivial(messages):
        new_summary = previous
        status = "skipped_trivial"
    else:
        new_summary = components.summarize(previous, messages)
        if not isinstance(new_summary, str) or not new_summary.strip():
            raise ValueError("Summarizer returned an empty summary.")
        status = "processed"

    ops.save_conversation_summary(
        conversation_id=conversation_id,
        summary_text=new_summary,
        last_message_id=messages[-1]["id"],
        message_count=(existing.get("message_count") or 0) + len(messages),
    )
    ops.set_processing_state(
        conversation_id, "summary", "success",
        last_message_id=messages[-1]["id"]
    )

    return _result(
        status, messages,
        has_more=_has_more(conversation_id, messages, batch_size)
    )


def _run_memory(conversation_id, customer_id, components, batch_size,
                start_cursor):
    if customer_id is None:
        return _result("skipped_no_customer")

    cursor = start_cursor
    messages = ops.get_messages_after(conversation_id, cursor, batch_size)

    if not messages:
        return _result("up_to_date")

    actions = {"add": 0, "update": 0, "no_change": 0}
    status = "skipped_trivial"

    if not _all_trivial(messages):
        status = "processed"
        valid_ids = {m["id"] for m in messages}

        extracted = [
            memory for memory in components.extract_memories(messages)
            if memory.source_message_id in valid_ids
        ]

        if extracted:
            decisions = components.consolidate_memories(
                customer_id, extracted
            )
            components.apply_memory_decisions(
                customer_id, conversation_id, extracted, decisions
            )
            for decision in decisions:
                action = decision["action"]
                actions[action] = actions.get(action, 0) + 1

    ops.set_processing_state(
        conversation_id, "memory", "success",
        last_message_id=messages[-1]["id"]
    )

    return _result(
        status, messages,
        has_more=_has_more(conversation_id, messages, batch_size),
        memory_actions=actions,
    )


def _run_events(conversation_id, customer_id, components, batch_size,
                start_cursor):
    if customer_id is None:
        return _result("skipped_no_customer")

    cursor = start_cursor
    messages = ops.get_messages_after(conversation_id, cursor, batch_size)

    if not messages:
        return _result("up_to_date")

    facts = []
    status = "skipped_trivial"

    if not _all_trivial(messages):
        status = "processed"
        valid_ids = {m["id"] for m in messages}
        facts = [
            f for f in components.extract_events(messages)
            if f.source_message_id in valid_ids
        ]

    items = [
        {
            "source_message_id": f.source_message_id,
            "event_type": f.event_type,
            "title": f.title,
            "details": f.details.model_dump(),
            "confidence": f.confidence,
        }
        for f in facts
    ]

    # Events and cursor are committed in one transaction.
    saved = ops.save_business_events_batch(
        customer_id,
        conversation_id,
        items,
        processed_through_message_id=messages[-1]["id"],
    )

    return _result(
        status, messages,
        has_more=_has_more(conversation_id, messages, batch_size),
        events_created=sum(1 for e in saved if e["created"]),
        events_duplicate=sum(1 for e in saved if not e["created"]),
        event_ids=[e["id"] for e in saved],
    )


_STEPS = {
    "summary": _run_summary,
    "memory": _run_memory,
    "events": _run_events,
}


def process_conversation(
    conversation_id,
    new_message_ids=None,
    components=None,
    only=None,
    batch_size=DEFAULT_BATCH_SIZE,
):
    """Run the intelligence pipeline for one conversation.

    new_message_ids: optional ids of newly saved messages; validated to
        belong to the conversation. Selection of work is cursor-based,
        so passing ids never causes re-processing.
    components: IntelligenceComponents (defaults to real Gemini ones).
    only: optional subset of COMPONENTS to run.
    """
    conversation = ops.get_conversation(conversation_id)

    if conversation is None:
        raise ConversationNotFoundError(
            f"Conversation {conversation_id} not found."
        )

    if new_message_ids:
        found = {
            m["id"] for m in ops.get_conversation_messages(
                conversation_id, limit=None
            )
        }
        missing = sorted(set(new_message_ids) - found)
        if missing:
            raise InvalidMessageReferenceError(
                f"Messages {missing} do not belong to conversation "
                f"{conversation_id}."
            )

    selected = list(only) if only else list(COMPONENTS)
    unknown = set(selected) - set(COMPONENTS)
    if unknown:
        raise ValueError(f"Unknown components: {sorted(unknown)}")

    lock = _lock_for(conversation_id)
    if not lock.acquire(blocking=False):
        raise ProcessingInProgressError(
            f"Conversation {conversation_id} is already being processed."
        )

    try:
        if components is None:
            components = default_components()

        customer_id = conversation["customer_id"]
        results = {}

        # Snapshot cursors before any step runs: the memory fallback
        # reads the summary cursor, which the summary step advances.
        start_cursors = {
            name: _component_cursor(conversation_id, name)
            for name in ("memory", "events")
        }

        for name in selected:
            try:
                results[name] = _STEPS[name](
                    conversation_id=conversation_id,
                    customer_id=customer_id,
                    components=components,
                    batch_size=batch_size,
                    start_cursor=start_cursors.get(name),
                )
            except Exception as exc:
                logger.exception(
                    "Intelligence component %s failed for conversation %s",
                    name, conversation_id,
                )
                try:
                    ops.set_processing_state(
                        conversation_id, name, "failed",
                        error=f"{type(exc).__name__}: {exc}"
                    )
                except Exception:
                    logger.exception("Could not record failure state.")

                failed = _result("failed")
                failed["error"] = type(exc).__name__
                results[name] = failed

        statuses = [r["status"] for r in results.values()]
        if all(s == "failed" for s in statuses):
            overall = "failed"
        elif "failed" in statuses:
            overall = "partial"
        elif all(s in ("up_to_date", "skipped_no_customer") for s in statuses):
            overall = "up_to_date"
        else:
            overall = "completed"

        logger.info(
            "Processed conversation %s: %s", conversation_id, overall
        )

        return {
            "conversation_id": conversation_id,
            "customer_id": customer_id,
            "status": overall,
            "components": results,
        }

    finally:
        lock.release()
