
import re
from typing import Literal
from pydantic import BaseModel, Field

from database.operations import save_business_event


class EventDetails(BaseModel):
    product: str | None = Field(
        default=None, description="Product name exactly as mentioned."
    )
    quantity: float | None = Field(
        default=None, description="Quantity explicitly stated."
    )
    unit: str | None = Field(
        default=None, description="Unit of quantity, e.g. sqft."
    )
    amount: float | None = Field(
        default=None, description="Money amount explicitly stated."
    )
    currency: str | None = Field(
        default=None, description="Currency, e.g. INR."
    )
    date: str | None = Field(
        default=None,
        description="Date or deadline exactly as stated (e.g. 'Friday')."
    )
    notes: str | None = Field(
        default=None, description="Other explicitly stated detail."
    )
    evidence: str | None = Field(
        default=None,
        description="Short verbatim quote from the source message that "
                    "supports this event."
    )


class BusinessEventFact(BaseModel):
    event_type: Literal[
        "product_enquiry",
        "quotation_request",
        "order_confirmation",
        "order_modification",
        "payment_commitment",
        "payment_received",
        "delivery_update",
        "customer_complaint",
        "follow_up",
        "other"
    ]

    title: str = Field(
        description="Short, clear title describing the business event."
    )

    source_message_id: int = Field(
        description="ID of the message that supports this event."
    )

    details: EventDetails = Field(
        default_factory=EventDetails,
        description="Structured details explicitly supported by the message."
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence that this event was correctly identified."
    )


class BusinessEventExtraction(BaseModel):
    events: list[BusinessEventFact] = Field(
        default_factory=list,
        description="Business events identified in the supplied messages."
    )


def extract_business_events(messages):
    """messages: list of dicts with 'id', 'direction' and 'content'."""

    if not messages:
        return []

    from agent.memory import llm  # lazy import: keeps DB code LLM-free

    prompt = f"""
You are a business event extraction system for an AI back-office
assistant used by Indian MSMEs.

Identify concrete business events in the supplied messages.

MESSAGES:
{messages}

EVENT TYPES:
- product_enquiry: customer asks about a product, availability or price.
- quotation_request: customer explicitly asks for a quote/quotation.
- order_confirmation: customer EXPLICITLY confirms a purchase
  (see ORDER CONFIRMATION RULES).
- order_modification: customer explicitly changes an existing order.
- payment_commitment: someone commits to pay in future.
- payment_received: a payment is explicitly stated as made/received.
- delivery_update: information about dispatch or delivery status/date.
- customer_complaint: customer reports a problem or dissatisfaction.
- follow_up: an explicit promise to get back / contact again later.
- other: a clear business event not covered above.

ORDER CONFIRMATION RULES:
- Use order_confirmation ONLY when the customer unambiguously commits
  to the purchase, e.g. "I confirm the order", "order confirmed",
  "go ahead with the order for 200 sqft".
- Booking/reservation language that is a question, conditional,
  tentative or awaiting price/availability is NOT a confirmed order:
  "can you book 200 sqft?", "please reserve it if available",
  "I want to book, send the rate", "book it for now, will confirm".
  Classify these as product_enquiry (or quotation_request if a
  price/quote is asked for).
- When unsure between an order and an enquiry, choose the enquiry.

PAYMENT RULES:
- Future or promised payment ("will pay tomorrow", "sending advance
  soon") is payment_commitment.
- payment_received only when the message states the payment has
  already been made or received ("paid", "transferred", "received").

DETAIL RULES (NO INVENTION):
- Fill a details field only if its value appears in the source message.
- product must be copied as written in the message.
- quantity and amount must be numbers written in the message; never
  calculate, convert or estimate them.
- date must be copied as written ("tomorrow", "Friday"); do not
  convert to calendar dates.
- notes: leave null unless the message states an extra concrete fact
  not captured by other fields. Never put assumptions, inferences,
  summaries or advice in notes.
- evidence: copy a short exact quote (verbatim, max ~20 words) from
  the source message that supports the event.
- Leave every unsupported field null.

CONFIDENCE CALIBRATION:
- 0.9-1.0: wording is explicit and unambiguous.
- 0.7-0.89: clear but phrased indirectly or missing some details.
- 0.5-0.69: plausible but ambiguous interpretation.
- Below 0.5: do not return the event.
- Do not give every event the same score; 1.0 is only for
  explicit, verbatim statements.

GENERAL RULES:
1. Extract only facts explicitly supported by the messages.
2. Never classify an enquiry, interest, price question or quotation
   request as order_confirmation.
3. Every event must use the id of an actual supplied message as
   source_message_id.
4. Inbound messages are from the customer; outbound are from the
   business. Customer intents (enquiry, order, complaint) must come
   from inbound messages.
5. Do not create duplicate events for the same fact.
6. Ignore greetings and small talk. Return an empty list if there are
   no business events.

Return structured events only.
"""

    structured_llm = llm.with_structured_output(BusinessEventExtraction)
    result = structured_llm.invoke(prompt)

    return apply_extraction_guards(result.events, messages)


# Deterministic post-processing (no LLM)

MIN_CONFIDENCE = 0.5
FINAL_STATE_MIN_CONFIDENCE = 0.8

# Low-confidence "final" events are downgraded to their weaker form.
DOWNGRADE = {
    "order_confirmation": "product_enquiry",
    "payment_received": "payment_commitment",
}


def _numbers_in(text):
    return {
        float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))
    }


def _strip_unsupported_details(details, text):
    lowered = text.lower()

    if details.product and details.product.strip().lower() not in lowered:
        details.product = None

    numbers = _numbers_in(text)
    if details.quantity is not None and details.quantity not in numbers:
        details.quantity = None
    if details.amount is not None and details.amount not in numbers:
        details.amount = None

    if details.date and details.date.strip().lower() not in lowered:
        details.date = None

    if details.evidence:
        quote = " ".join(details.evidence.split()).lower()
        if quote not in " ".join(lowered.split()):
            details.evidence = None

    return details


def apply_extraction_guards(events, messages):
    texts = {m["id"]: m.get("content", "") for m in messages if "id" in m}
    guarded = []

    for event in events:
        if event.source_message_id not in texts:
            continue
        if event.confidence < MIN_CONFIDENCE:
            continue

        if (
            event.event_type in DOWNGRADE
            and event.confidence < FINAL_STATE_MIN_CONFIDENCE
        ):
            event.event_type = DOWNGRADE[event.event_type]
            event.title = f"[Unconfirmed] {event.title}"

        event.details = _strip_unsupported_details(
            event.details, texts[event.source_message_id]
        )
        guarded.append(event)

    return guarded


def store_business_events(customer_id, conversation_id, events):
    saved = []

    for event in events:
        result = save_business_event(
            customer_id=customer_id,
            conversation_id=conversation_id,
            source_message_id=event.source_message_id,
            event_type=event.event_type,
            title=event.title,
            details=event.details.model_dump(),
            confidence=event.confidence
        )
        saved.append(result)

    return saved
