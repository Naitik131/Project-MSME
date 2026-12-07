"""Enquiry agent: connects conversation intelligence to the action engine.

A LangGraph workflow of deterministic nodes (no extra LLM calls):

    detect -> context -> lookup -> interpret -> respond -> record

* Product/quantity come from the business events already extracted by the
  intelligence pipeline when available, otherwise from a deterministic parser.
* Stock is only ever stated from a verified result of the registered
  `mock.check_inventory` tool. Prices are never mentioned.
* Every tool call goes through actions.service (autonomy policy, approval,
  permissions, idempotency, verification, audit). The agent never touches
  connectors or credentials.
* Uncertain stock and tool failures never produce a customer reply; they
  raise an owner alert (a `check_inventory` recommendation) instead.
* No orders, reservations or purchases are ever created.
"""
import json
import logging
import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from actions import registry as action_registry, service as actions
from integrations import manager
from database import operations as ops
from database.models import DEFAULT_WORKSPACE_ID, BusinessEvent, Message, Recommendation
from services import audit
from services.errors import ConflictError, PermissionDeniedError

logger = logging.getLogger("msme.agent")

AGENT = "agent:enquiry"
COMPONENT = "action_agent"
LOOKUP_ACTION = "mock.check_inventory"
REPLY_ACTION = "mock.reply_to_customer"
ENQUIRY_EVENT_TYPES = ("product_enquiry", "quotation_request")

# Deterministic parsing

_ENQUIRY = re.compile(
    r"\b(do you (?:still )?have|have you got|got any|in stock|available|availability|stock of|"
    r"how much .{0,30}(have|left|stock))\b", re.I)
_UNIT = r"(?:sq\.?\s*ft\.?|sqft|sft|square\s+f(?:ee|oo)t|sq\.?\s*feet)"
_QTY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(" + _UNIT + r"|slabs?|boxes|pieces|pcs)\b", re.I)
_END = r"(?=\s+(?:available|in\s+stock|marble|granite|tiles?|right\s+now|now|today)\b|\s*[?.!,]|\s*$)"
_PRODUCT_AFTER_QTY = re.compile(
    r"\d[\d,]*(?:\.\d+)?\s*(?:" + _UNIT + r"|slabs?|boxes|pieces|pcs)\s+(?:of\s+)?"
    r"(?P<p>[A-Za-z][A-Za-z0-9 \-]{1,60}?)" + _END, re.I)
_PRODUCT_AFTER_VERB = re.compile(
    r"\b(?:do you (?:still )?have|have you got|got any|stock of|availability of)\s+(?:any\s+|some\s+)?"
    r"(?P<p>[A-Za-z][A-Za-z0-9 \-]{1,60}?)" + _END, re.I)
_NOT_PRODUCTS = {"it", "that", "this", "them", "those", "the same", "same", "any", "some",
                 "stock", "anything", "more", "enough"}
_REFERENCE = re.compile(r"\b(it|that|this|same|them)\b", re.I)


def _number(value):
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _is_sqft(unit) -> bool:
    return unit is None or bool(re.fullmatch(_UNIT, str(unit).strip(), re.I))


def parse_enquiry(text: str) -> dict:
    """Deterministic extraction: {is_enquiry, product, quantity, unit}."""
    text = text or ""
    product = None
    for pattern in (_PRODUCT_AFTER_QTY, _PRODUCT_AFTER_VERB):
        m = pattern.search(text)
        if m and m.group("p").strip().lower() not in _NOT_PRODUCTS:
            product = m.group("p").strip()
            break
    quantity = unit = None
    q = _QTY.search(text)
    if q:
        quantity = _number(q.group(1))
        unit = "sqft" if _is_sqft(q.group(2)) else q.group(2).lower()
    return {
        "is_enquiry": bool(_ENQUIRY.search(text)),
        "product": product,
        "quantity": quantity,
        "unit": unit,
    }


def _fmt(n) -> str:
    return f"{n:,.0f}" if float(n).is_integer() else f"{n:,.1f}"


# Graph state & nodes

class EnquiryState(TypedDict, total=False):
    workspace_id: int
    conversation_id: int
    customer_id: int | None
    message_id: int
    text: str
    is_enquiry: bool
    enquiry: dict
    customer: dict | None
    context: dict
    lookup: dict | None
    outcome: str
    reply_body: str | None
    rationale: str
    reply: dict | None
    alert_id: int | None
    steps: list[str]


def _step(state, note):
    return [*state.get("steps", []), note]


def detect(state: EnquiryState):
    parsed = parse_enquiry(state["text"])
    with ops.SessionLocal() as session:
        events = session.scalars(select(BusinessEvent).where(
            BusinessEvent.source_message_id == state["message_id"],
            BusinessEvent.event_type.in_(ENQUIRY_EVENT_TYPES),
        ).order_by(BusinessEvent.id)).all()
        event_details = [json.loads(e.details or "{}") for e in events]

    enquiry = {"product": parsed["product"], "quantity": parsed["quantity"],
               "unit": parsed["unit"], "source": "parser"}
    for details in event_details:  # AI-extracted facts (already guarded) take precedence
        if details.get("product"):
            enquiry.update(product=details["product"], source="business_event")
        if _number(details.get("quantity")) is not None:
            unit = details.get("unit")
            enquiry.update(quantity=_number(details["quantity"]),
                           unit="sqft" if _is_sqft(unit) else str(unit).lower())
    is_enquiry = bool(event_details) or parsed["is_enquiry"]
    return {"is_enquiry": is_enquiry, "enquiry": enquiry,
            "steps": _step(state, f"detect: enquiry={is_enquiry} source={enquiry['source']}")}


def context(state: EnquiryState):
    customer_id = state.get("customer_id")
    customer = ops.get_customer(customer_id) if customer_id else None
    memories = ops.get_customer_memories(customer_id)[:5] if customer_id else []
    enquiry = dict(state["enquiry"])

    # "Do you still have it?" -> resolve from this customer's latest enquiry.
    if not enquiry["product"] and customer_id and _REFERENCE.search(state["text"]):
        with ops.SessionLocal() as session:
            previous = session.scalars(select(BusinessEvent).where(
                BusinessEvent.customer_id == customer_id,
                BusinessEvent.event_type.in_(ENQUIRY_EVENT_TYPES),
                BusinessEvent.source_message_id < state["message_id"],
            ).order_by(BusinessEvent.id.desc())).first()
            product = json.loads(previous.details or "{}").get("product") if previous else None
        if product:
            enquiry.update(product=product, source="customer_context")

    return {"customer": customer, "enquiry": enquiry,
            "context": {"customer_name": (customer or {}).get("name"),
                        "memories": [m["content"] for m in memories]},
            "steps": _step(state, f"context: memories={len(memories)} product={enquiry['product']!r}")}


def lookup(state: EnquiryState):
    product = state["enquiry"]["product"]
    if not product:
        return {"lookup": None, "steps": _step(state, "lookup: skipped (no product)")}

    ws, msg = state["workspace_id"], state["message_id"]
    # Agent not set up (integration not connected / no read permission):
    # do nothing rather than queue actions that cannot run.
    definition = action_registry.get(LOOKUP_ACTION)
    with ops.SessionLocal() as session:
        try:
            manager.require_permission(session, ws, definition.provider, definition.permission)
        except PermissionDeniedError as exc:
            return {"lookup": {"action": {}, "blocked": str(exc)},
                    "steps": _step(state, f"lookup: unavailable ({exc})")}
    action, _ = actions.propose(
        ws, LOOKUP_ACTION, {"product": product}, initiated_by=AGENT, source_type="agent",
        idempotency_key=f"agent:{msg}:lookup",
        customer_id=state.get("customer_id"), conversation_id=state["conversation_id"],
    )
    if action["status"] in ("proposed", "approved", "failed"):
        try:
            action = actions.execute(ws, action["id"])
        except PermissionDeniedError as exc:
            return {"lookup": {"action": action, "blocked": str(exc)},
                    "steps": _step(state, f"lookup: blocked ({exc})")}
        except ConflictError as exc:
            action = actions.get_action(ws, action["id"])
            return {"lookup": {"action": action, "blocked": str(exc)},
                    "steps": _step(state, f"lookup: not run ({exc})")}
    return {"lookup": {"action": action},
            "steps": _step(state, f"lookup: action {action['id']} {action['status']}")}


def interpret(state: EnquiryState):
    enquiry, lk = state["enquiry"], state.get("lookup")
    if not enquiry["product"]:
        outcome = "missing_product"
    elif lk is None or lk.get("blocked"):
        status = (lk or {}).get("action", {}).get("status")
        outcome = {"awaiting_approval": "lookup_awaiting_approval",
                   "rejected": "lookup_restricted",
                   "failed": "tool_failed"}.get(status, "tool_unavailable")
    elif lk["action"]["status"] == "awaiting_approval":
        outcome = "lookup_awaiting_approval"
    elif lk["action"]["status"] == "rejected":
        outcome = "lookup_restricted"
    elif lk["action"]["status"] != "completed":
        outcome = "tool_failed"
    else:
        data = (lk["action"]["result"] or {}).get("data") or {}
        qty = enquiry["quantity"] if enquiry.get("unit") in (None, "sqft") else None
        if data.get("ambiguous"):
            outcome = "ambiguous_product"
        elif not data.get("found"):
            outcome = "not_found"
        elif not data.get("stock_verified"):
            outcome = "uncertain"
        elif data["available_sqft"] <= 0:
            outcome = "out_of_stock"
        elif qty is None:
            outcome = "available_quantity_unspecified"
        elif data["available_sqft"] >= qty:
            outcome = "available"
        else:
            outcome = "insufficient"
    return {"outcome": outcome, "steps": _step(state, f"interpret: {outcome}")}


def respond(state: EnquiryState):
    """Draft a reply from templates using verified facts only; propose it."""
    outcome, enquiry = state["outcome"], state["enquiry"]
    data = ((state.get("lookup") or {}).get("action", {}).get("result") or {}).get("data") or {}
    name = ((state.get("context") or {}).get("customer_name") or "").split(" ")[0]
    hi = f"Hi {name}, " if name else "Hi, "
    product = data.get("product") or enquiry.get("product")
    qty = enquiry.get("quantity")
    avail = data.get("available_sqft")

    body = {
        "available": lambda: (
            f"{hi}yes, we currently have {_fmt(avail)} sqft of {product} in stock, which covers the "
            f"{_fmt(qty)} sqft you asked for. Let us know if you'd like to go ahead and we'll confirm the details."),
        "available_quantity_unspecified": lambda: (
            f"{hi}we currently have {_fmt(avail)} sqft of {product} in stock. How much do you need?"),
        "insufficient": lambda: (
            f"{hi}we currently have {_fmt(avail)} sqft of {product} in stock, which is less than the "
            f"{_fmt(qty)} sqft you asked for. Would a partial quantity work, or would you like us to "
            f"let you know when more is available?"),
        "out_of_stock": lambda: (
            f"{hi}{product} is currently out of stock. Would you like us to let you know when it is available again?"),
        "not_found": lambda: (
            f"{hi}we couldn't find \"{enquiry['product']}\" in our current stock list. "
            f"Could you confirm the exact product name?"),
        "ambiguous_product": lambda: (
            f"{hi}could you confirm which product you mean: {' or '.join(data.get('candidates', []))}?"),
        "missing_product": lambda: (
            f"{hi}which product are you asking about? Please share the product name and the quantity you need."),
    }.get(outcome)

    if body is None:  # uncertain stock / tool problems: never answer the customer
        return {"reply_body": None, "reply": None,
                "steps": _step(state, "respond: no customer reply (needs owner)")}

    text = body()
    lookup_id = (state.get("lookup") or {}).get("action", {}).get("id")
    rationale = f"Outcome: {outcome}." + (
        f" Stock verified by action #{lookup_id} ({_fmt(avail)} sqft)." if avail is not None else "")
    reply, _ = actions.propose(
        state["workspace_id"], REPLY_ACTION,
        {"conversation_id": state["conversation_id"], "body": text, "rationale": rationale},
        initiated_by=AGENT, source_type="agent",
        idempotency_key=f"agent:{state['message_id']}:reply",
        customer_id=state.get("customer_id"), conversation_id=state["conversation_id"],
    )
    if reply["status"] == "proposed":  # autonomous by policy
        try:
            reply = actions.execute(state["workspace_id"], reply["id"])
        except (PermissionDeniedError, ConflictError) as exc:
            logger.info("Autonomous reply %s not executed: %s", reply["id"], exc)
            reply = actions.get_action(state["workspace_id"], reply["id"])
    return {"reply_body": text, "reply": reply, "rationale": rationale,
            "steps": _step(state, f"respond: reply action {reply['id']} {reply['status']}")}


_ALERTS = {
    "uncertain": "Stock for {p} is not verified (last counted {d}); check before replying.",
    "tool_failed": "Inventory lookup for {p} failed; check stock manually.",
    "lookup_awaiting_approval": "Inventory lookup for {p} is waiting for your approval.",
    "lookup_restricted": "Inventory lookup is restricted for the agent; check {p} stock manually.",
}


def record(state: EnquiryState):
    """Raise an owner alert when the agent could not answer, and audit the run."""
    outcome = state["outcome"]
    alert_id = None
    lookup_action = (state.get("lookup") or {}).get("action") or {}
    with ops.SessionLocal() as session:
        with session.begin():
            if outcome in _ALERTS and state.get("customer_id"):
                from services.recommendations import _issue_key

                dedupe_key = f"agent-enquiry:{state['message_id']}"
                existing = session.scalar(select(Recommendation).where(Recommendation.dedupe_key == dedupe_key))
                if existing is None:
                    data = (lookup_action.get("result") or {}).get("data") or {}
                    product = data.get("product") or state["enquiry"]["product"]
                    rec = Recommendation(
                        customer_id=state["customer_id"],
                        conversation_id=state["conversation_id"],
                        source_message_id=state["message_id"],
                        dedupe_key=dedupe_key,
                        issue_key=_issue_key(state["customer_id"], "check_inventory", product,
                                             state["conversation_id"]),
                        recommendation_type="check_inventory",
                        title=f"Verify stock: {product}",
                        description=_ALERTS[outcome].format(p=product, d=data.get("last_counted", "unknown")),
                        evidence=json.dumps({"message_id": state["message_id"], "outcome": outcome,
                                             "action_id": lookup_action.get("id"),
                                             "requested_quantity": state["enquiry"].get("quantity")}),
                        priority="high",
                        status="pending",
                    )
                    session.add(rec)
                    session.flush()
                    audit.record(session, "recommendation", rec.id, "recommendation.created",
                                 {"source": AGENT, "outcome": outcome}, actor=AGENT)
                    alert_id = rec.id
                else:
                    alert_id = existing.id
            audit.record(session, "conversation", state["conversation_id"], "agent.enquiry_handled", {
                "message_id": state["message_id"],
                "outcome": outcome,
                "lookup_action_id": lookup_action.get("id"),
                "reply_action_id": (state.get("reply") or {}).get("id"),
                "alert_id": alert_id,
            }, actor=AGENT)
    return {"alert_id": alert_id, "steps": _step(state, f"record: alert={alert_id}")}


def _build_graph():
    g = StateGraph(EnquiryState)
    for name, fn in (("detect", detect), ("context", context), ("lookup", lookup),
                     ("interpret", interpret), ("respond", respond), ("record", record)):
        g.add_node(name, fn)
    g.add_edge(START, "detect")
    g.add_conditional_edges("detect", lambda s: "context" if s["is_enquiry"] else END,
                            {"context": "context", END: END})
    g.add_edge("context", "lookup")
    g.add_edge("lookup", "interpret")
    g.add_edge("interpret", "respond")
    g.add_edge("respond", "record")
    g.add_edge("record", END)
    return g.compile()


enquiry_graph = _build_graph()


def _summary(state) -> dict[str, Any]:
    reply = state.get("reply") or {}
    lookup_action = (state.get("lookup") or {}).get("action") or {}
    return {
        "message_id": state["message_id"],
        "is_enquiry": state.get("is_enquiry", False),
        "outcome": state.get("outcome", "not_enquiry"),
        "product": (state.get("enquiry") or {}).get("product"),
        "quantity": (state.get("enquiry") or {}).get("quantity"),
        "lookup_action_id": lookup_action.get("id"),
        "lookup_status": lookup_action.get("status"),
        "reply_action_id": reply.get("id"),
        "reply_status": reply.get("status"),
        "reply_body": state.get("reply_body"),
        "alert_id": state.get("alert_id"),
        "steps": state.get("steps", []),
    }


def handle_message(conversation_id: int, message_id: int, workspace_id: int = DEFAULT_WORKSPACE_ID) -> dict:
    """Run the enquiry workflow for one inbound message (idempotent)."""
    with ops.SessionLocal() as session:
        message = session.get(Message, message_id)
        if message is None or message.conversation_id != conversation_id:
            raise ValueError(f"Message {message_id} is not in conversation {conversation_id}.")
        if message.direction != "inbound":
            return {"message_id": message_id, "is_enquiry": False, "outcome": "not_inbound", "steps": []}
        conversation = ops.get_conversation(conversation_id)
        state: EnquiryState = {
            "workspace_id": workspace_id,
            "conversation_id": conversation_id,
            "customer_id": conversation["customer_id"] if conversation else None,
            "message_id": message_id,
            "text": message.content,
            "steps": [],
        }
    return _summary(enquiry_graph.invoke(state))


def run_for_conversation(conversation_id: int, workspace_id: int = DEFAULT_WORKSPACE_ID, limit: int = 10) -> dict:
    """Process new inbound messages after the agent cursor.

    First run: only the latest message, and only if it is an unanswered
    inbound message, so historical conversations don't trigger replies.
    """
    state = ops.get_processing_state(conversation_id, COMPONENT)
    if state is None:
        latest = ops.get_messages_after(conversation_id, 0, limit=100000)[-1:]
        candidates = [m for m in latest if m["direction"] == "inbound"]
        cursor_to = latest[0]["id"] if latest else 0
    else:
        new = ops.get_messages_after(conversation_id, state["last_message_id"], limit=limit)
        candidates = [m for m in new if m["direction"] == "inbound"]
        cursor_to = new[-1]["id"] if new else state["last_message_id"]

    results, errors = [], []
    for m in candidates:
        try:
            results.append(handle_message(conversation_id, m["id"], workspace_id))
        except Exception as exc:  # contained; actions already recorded stay visible
            logger.exception("Enquiry agent failed on message %s", m["id"])
            errors.append({"message_id": m["id"], "error": type(exc).__name__})

    if errors:  # retry failed messages on the next run
        cursor_to = min(e["message_id"] for e in errors) - 1
    ops.set_processing_state(conversation_id, COMPONENT, "failed" if errors else "completed",
                             last_message_id=cursor_to,
                             error="; ".join(e["error"] for e in errors) or None)
    return {"conversation_id": conversation_id, "results": results, "errors": errors}
