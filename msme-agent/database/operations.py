import json

from sqlalchemy import select , func
from database.connection import SessionLocal
from database.models import (
    Customer, Product, Order, Message,
    Conversation, ConversationSummary,CustomerMemory,
    BusinessEvent, IntelligenceProcessingState
)

# 1. ADD CUSTOMER

def add_customer(name, phone, email=None):

    with SessionLocal() as db:

        customer = Customer(
            name=name,
            phone=phone,
            email=email
        )

        db.add(customer)
        db.commit()
        db.refresh(customer)

        return {
            "id": customer.id,
            "name": customer.name,
            "phone": customer.phone
        }


# 2. FIND CUSTOMER BY PHONE

def get_customer_by_phone(phone):

    with SessionLocal() as db:

        customer = db.scalar(
            select(Customer).where(
                Customer.phone == phone
            )
        )

        if customer is None:
            return None

        return {
            "id": customer.id,
            "name": customer.name,
            "phone": customer.phone,
            "email": customer.email
        }


# 3. ADD PRODUCT

def add_product(name, category, stock_sqft, price_per_sqft):

    with SessionLocal() as db:

        product = Product(
            name=name,
            category=category,
            stock_sqft=stock_sqft,
            price_per_sqft=price_per_sqft
        )

        db.add(product)
        db.commit()
        db.refresh(product)

        return {
            "id": product.id,
            "name": product.name,
            "stock_sqft": product.stock_sqft
        }


# 4. CHECK INVENTORY

def check_inventory(product_name):

    with SessionLocal() as db:

        product = db.scalar(
            select(Product).where(
                func.lower(Product.name) == product_name.lower()
            )
        )

        if product is None:
            return None

        return {
            "name": product.name,
            "stock_sqft": product.stock_sqft,
            "price_per_sqft": product.price_per_sqft,
            "available": product.stock_sqft > 0
        }


# 5. SAVE INCOMING MESSAGE


def save_message(
    content,
    customer_id=None,
    intent="other",
    channel="manual",
    conversation_id=None,
    direction="inbound"
):

    if not isinstance(content, str):
        raise TypeError(
            f"Message content must be a string, got {type(content)}"
        )
    with SessionLocal() as session:
        message = Message(
            content=content,
            customer_id=customer_id,
            intent=intent,
            channel=channel,
            conversation_id=conversation_id,
            direction=direction
        )

        session.add(message)
        session.commit()
        session.refresh(message)

        return {
            "id": message.id,
            "content": message.content,
            "customer_id": message.customer_id,
            "conversation_id": message.conversation_id,
            "intent": message.intent
        }


# 6. GET CUSTOMER MESSAGES

def get_customer_messages(customer_id):

    with SessionLocal() as db:

        messages = db.scalars(
            select(Message)
            .where(Message.customer_id == customer_id)
            .order_by(Message.created_at.desc())
        ).all()

        return [
            {
                "id": msg.id,
                "content": msg.content,
                "intent": msg.intent,
                "channel": msg.channel,
                "status": msg.status
            }
            for msg in messages
        ]


def create_conversation(customer_id=None, channel="manual"):
    with SessionLocal() as session:
        conversation = Conversation(
            customer_id=customer_id,
            channel=channel
        )

        session.add(conversation)
        session.commit()
        session.refresh(conversation)

        return {
            "id": conversation.id,
            "customer_id": conversation.customer_id,
            "channel": conversation.channel,
            "status": conversation.status
        }

def get_conversation(conversation_id):
    with SessionLocal() as session:
        conversation = session.get(Conversation, conversation_id)

        if conversation is None:
            return None

        return {
            "id": conversation.id,
            "customer_id": conversation.customer_id,
            "channel": conversation.channel,
            "status": conversation.status
        }


def get_conversation_summary(conversation_id):
    with SessionLocal() as session:
        summary = session.scalar(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id == conversation_id
            )
        )

        if summary is None:
            return None

        return {
            "summary": summary.summary,
            "message_count": summary.message_count,
            "last_message_id": summary.last_message_id
        }

def get_unsummarized_messages(conversation_id):
    with SessionLocal() as session:

        summary = session.scalar(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id == conversation_id
            )
        )

        last_message_id = (
            summary.last_message_id if summary else 0
        )

        messages = session.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.id > last_message_id
            )
            .order_by(Message.id.asc())
        ).all()

        return [
            {
                "id": message.id,
                "direction": message.direction,
                "content": message.content
            }
            for message in messages
        ]
def save_conversation_summary(
    conversation_id,
    summary_text,
    last_message_id,
    message_count
):
    with SessionLocal() as session:

        summary = session.scalar(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id == conversation_id
            )
        )

        if summary is None:
            summary = ConversationSummary(
                conversation_id=conversation_id,
                summary=summary_text,
                last_message_id=last_message_id,
                message_count=message_count
            )

            session.add(summary)

        else:
            summary.summary = summary_text
            summary.last_message_id = last_message_id
            summary.message_count = message_count

        session.commit()
        session.refresh(summary)

        return {
            "conversation_id": summary.conversation_id,
            "summary": summary.summary,
            "last_message_id": summary.last_message_id,
            "message_count": summary.message_count
        }

def get_recent_messages(conversation_id, limit=6):
    with SessionLocal() as session:
        messages = session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
            .limit(limit)
        ).all()

        messages.reverse()

        return [
            {
                "direction": message.direction,
                "content": message.content
            }
            for message in messages
        ]


    
def save_customer_memory(
    customer_id,
    memory_type,
    content,
    source_message_id=None,
    conversation_id=None,
    confidence=0.8
):
    with SessionLocal() as session:

        # Check whether this exact memory already exists
        existing = session.scalar(
            select(CustomerMemory).where(
                CustomerMemory.customer_id == customer_id,
                CustomerMemory.memory_type == memory_type,
                CustomerMemory.content == content,
                CustomerMemory.status == "active"
            )
        )

        if existing:
            return {
                "id": existing.id,
                "created": False,
                "content": existing.content
            }

        memory = CustomerMemory(
            customer_id=customer_id,
            memory_type=memory_type,
            content=content,
            source_message_id=source_message_id,
            conversation_id=conversation_id,
            confidence=confidence
        )

        session.add(memory)
        session.commit()
        session.refresh(memory)

        return {
            "id": memory.id,
            "created": True,
            "content": memory.content
        }


def get_customer_memories(customer_id):

    with SessionLocal() as session:

        memories = session.scalars(
            select(CustomerMemory)
            .where(
                CustomerMemory.customer_id == customer_id,
                CustomerMemory.status == "active"
            )
            .order_by(CustomerMemory.updated_at.desc())
        ).all()

        return [
            {
                "id": memory.id,
                "type": memory.memory_type,
                "content": memory.content,
                "confidence": memory.confidence,
                "source_message_id": memory.source_message_id
            }
            for memory in memories
        ]



def supersede_customer_memory(old_memory_id, new_memory_id):

    with SessionLocal() as session:

        old_memory = session.get(
            CustomerMemory,
            old_memory_id
        )

        new_memory = session.get(
            CustomerMemory,
            new_memory_id
        )

        if old_memory is None or new_memory is None:
            raise ValueError("Memory record not found.")

        if old_memory.customer_id != new_memory.customer_id:
            raise ValueError("Cannot supersede another customer's memory.")

        if old_memory.status != "active":
            raise ValueError("Old memory is not active.")

        old_memory.status = "superseded"
        old_memory.superseded_by_id = new_memory_id

        session.commit()

        return True


def update_customer_memory_atomic(
    old_memory_id,
    customer_id,
    conversation_id,
    memory_type,
    content,
    source_message_id=None,
    confidence=0.8
):
    with SessionLocal() as session:
        with session.begin():

            # 1. Retrieve the old memory
            old_memory = session.get(
                CustomerMemory,
                old_memory_id
            )

            if old_memory is None:
                raise ValueError("Old memory does not exist.")

            if old_memory.customer_id != customer_id:
                raise ValueError("Customer ID mismatch.")

            if old_memory.status != "active":
                raise ValueError("Old memory is not active.")

            if old_memory.memory_type != memory_type:
                raise ValueError("Memory types must match.")

            # 2. Prevent duplicate active memories
            duplicate = session.query(CustomerMemory).filter(
                CustomerMemory.customer_id == customer_id,
                CustomerMemory.memory_type == memory_type,
                CustomerMemory.content == content,
                CustomerMemory.status == "active",
                CustomerMemory.id != old_memory_id
            ).first()

            if duplicate:
                raise ValueError("Duplicate active memory already exists.")

            # 3. Create replacement memory
            new_memory = CustomerMemory(
                customer_id=customer_id,
                conversation_id=conversation_id,
                source_message_id=source_message_id,
                memory_type=memory_type,
                content=content,
                confidence=confidence,
                status="active"
            )

            session.add(new_memory)

            # Generate the new database ID
            session.flush()

            # 4. Supersede old memory
            old_memory.status = "superseded"
            old_memory.superseded_by_id = new_memory.id

            # Transaction commits automatically here

            result = {
                "action": "update",
                "old_memory_id": old_memory.id,
                "new_memory_id": new_memory.id,
                "content": new_memory.content
            }

        return result



def get_customer_memory_by_id(memory_id):
    with SessionLocal() as session:
        memory = session.get(CustomerMemory, memory_id)

        if memory is None:
            return None

        return {
            "id": memory.id,
            "customer_id": memory.customer_id,
            "type": memory.memory_type,
            "content": memory.content,
            "status": memory.status
        }


# BUSINESS EVENTS

BUSINESS_EVENT_TYPES = {
    "product_enquiry",
    "quotation_request",
    "order_confirmation",
    "order_modification",
    "payment_commitment",
    "payment_received",
    "delivery_update",
    "customer_complaint",
    "follow_up",
    "other",
}


def _business_event_to_dict(event):
    return {
        "id": event.id,
        "customer_id": event.customer_id,
        "conversation_id": event.conversation_id,
        "source_message_id": event.source_message_id,
        "event_type": event.event_type,
        "title": event.title,
        "details": json.loads(event.details or "{}"),
        "status": event.status,
        "confidence": event.confidence,
        "created_at": event.created_at,
    }


def _normalise_product(details):
    product = (details or {}).get("product")
    return product.strip().lower() if isinstance(product, str) else None


def _save_business_event_in_session(
    session,
    customer_id,
    conversation_id,
    source_message_id,
    event_type,
    title,
    details=None,
    confidence=0.8
):
    """Validate and add one event inside an open session (no commit)."""

    if event_type not in BUSINESS_EVENT_TYPES:
        raise ValueError(f"Invalid event type: {event_type}")

    details = {k: v for k, v in (details or {}).items() if v is not None}

    message = session.get(Message, source_message_id)

    if message is None:
        raise ValueError("Source message does not exist.")

    if message.conversation_id != conversation_id:
        raise ValueError("Source message is not in this conversation.")

    if (
        message.customer_id is not None
        and message.customer_id != customer_id
    ):
        raise ValueError("Source message belongs to another customer.")

    conversation = session.get(Conversation, conversation_id)

    if (
        conversation is not None
        and conversation.customer_id is not None
        and conversation.customer_id != customer_id
    ):
        raise ValueError("Conversation belongs to another customer.")

    # Duplicate = same source message, same event type, same product
    candidates = session.scalars(
        select(BusinessEvent).where(
            BusinessEvent.customer_id == customer_id,
            BusinessEvent.conversation_id == conversation_id,
            BusinessEvent.source_message_id == source_message_id,
            BusinessEvent.event_type == event_type
        )
    ).all()

    product = _normalise_product(details)

    for existing in candidates:
        existing_details = json.loads(existing.details or "{}")
        if _normalise_product(existing_details) == product:
            return existing, False

    event = BusinessEvent(
        customer_id=customer_id,
        conversation_id=conversation_id,
        source_message_id=source_message_id,
        event_type=event_type,
        title=title[:200],
        details=json.dumps(details, sort_keys=True),
        confidence=confidence
    )

    session.add(event)
    session.flush()

    return event, True


def save_business_event(
    customer_id,
    conversation_id,
    source_message_id,
    event_type,
    title,
    details=None,
    confidence=0.8
):
    with SessionLocal() as session:
        event, created = _save_business_event_in_session(
            session,
            customer_id=customer_id,
            conversation_id=conversation_id,
            source_message_id=source_message_id,
            event_type=event_type,
            title=title,
            details=details,
            confidence=confidence
        )
        session.commit()
        session.refresh(event)

        result = _business_event_to_dict(event)
        result["created"] = created
        return result


def save_business_events_batch(
    customer_id,
    conversation_id,
    events,
    processed_through_message_id=None
):
    """Save several events atomically.

    events: list of dicts with save_business_event keyword arguments
    (excluding customer_id/conversation_id). If
    processed_through_message_id is given, the "events" processing
    cursor is advanced in the same transaction, so events and cursor
    are either both stored or neither is.
    """
    results = []

    with SessionLocal() as session:
        with session.begin():
            for item in events:
                event, created = _save_business_event_in_session(
                    session,
                    customer_id=customer_id,
                    conversation_id=conversation_id,
                    **item
                )
                result = _business_event_to_dict(event)
                result["created"] = created
                results.append(result)

            if processed_through_message_id is not None:
                _upsert_processing_state(
                    session,
                    conversation_id,
                    "events",
                    status="success",
                    last_message_id=processed_through_message_id
                )

    return results


def get_customer_events(customer_id, event_type=None):
    with SessionLocal() as session:
        query = select(BusinessEvent).where(
            BusinessEvent.customer_id == customer_id
        )

        if event_type is not None:
            query = query.where(BusinessEvent.event_type == event_type)

        events = session.scalars(
            query.order_by(BusinessEvent.id.desc())
        ).all()

        return [_business_event_to_dict(e) for e in events]


def list_recent_events(limit=50, event_type=None):
    with SessionLocal() as session:
        query = select(BusinessEvent)

        if event_type is not None:
            query = query.where(BusinessEvent.event_type == event_type)

        events = session.scalars(
            query.order_by(BusinessEvent.id.desc()).limit(limit)
        ).all()

        return [_business_event_to_dict(e) for e in events]


def get_conversation_events(conversation_id):
    with SessionLocal() as session:
        events = session.scalars(
            select(BusinessEvent)
            .where(BusinessEvent.conversation_id == conversation_id)
            .order_by(BusinessEvent.id.asc())
        ).all()

        return [_business_event_to_dict(e) for e in events]


# INTELLIGENCE PROCESSING STATE

def _upsert_processing_state(
    session,
    conversation_id,
    component,
    status,
    last_message_id=None,
    error=None
):
    state = session.scalar(
        select(IntelligenceProcessingState).where(
            IntelligenceProcessingState.conversation_id == conversation_id,
            IntelligenceProcessingState.component == component
        )
    )

    if state is None:
        state = IntelligenceProcessingState(
            conversation_id=conversation_id,
            component=component,
            last_message_id=0,
            failure_count=0
        )
        session.add(state)

    state.status = status

    if last_message_id is not None:
        state.last_message_id = last_message_id

    if status == "failed":
        state.last_error = (error or "")[:1000]
        state.failure_count = (state.failure_count or 0) + 1
    else:
        state.last_error = None
        state.failure_count = 0

    return state


def get_processing_state(conversation_id, component):
    with SessionLocal() as session:
        state = session.scalar(
            select(IntelligenceProcessingState).where(
                IntelligenceProcessingState.conversation_id == conversation_id,
                IntelligenceProcessingState.component == component
            )
        )

        if state is None:
            return None

        return {
            "component": state.component,
            "last_message_id": state.last_message_id,
            "status": state.status,
            "last_error": state.last_error,
            "failure_count": state.failure_count,
            "updated_at": state.updated_at,
        }


def set_processing_state(
    conversation_id,
    component,
    status,
    last_message_id=None,
    error=None
):
    with SessionLocal() as session:
        with session.begin():
            _upsert_processing_state(
                session,
                conversation_id,
                component,
                status,
                last_message_id=last_message_id,
                error=error
            )


def get_messages_after(conversation_id, after_message_id=0, limit=50):
    with SessionLocal() as session:
        messages = session.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.id > (after_message_id or 0)
            )
            .order_by(Message.id.asc())
            .limit(limit)
        ).all()

        return [
            {
                "id": m.id,
                "direction": m.direction,
                "content": m.content
            }
            for m in messages
        ]


def get_latest_message_id(conversation_id):
    with SessionLocal() as session:
        return session.scalar(
            select(func.max(Message.id)).where(
                Message.conversation_id == conversation_id
            )
        ) or 0


# READ MODELS FOR API / DASHBOARD

def check_database():
    with SessionLocal() as session:
        session.execute(select(1))
    return True


def missing_tables():
    """Model tables absent from the database (i.e. migrate.py not yet run)."""
    from sqlalchemy import inspect
    from database.connection import Base

    with SessionLocal() as session:
        existing = set(inspect(session.get_bind()).get_table_names())
    return sorted(set(Base.metadata.tables) - existing)


def _customer_stats(session, customer_id):
    conversation_ids = select(Conversation.id).where(
        Conversation.customer_id == customer_id
    )

    last_message_at = session.scalar(
        select(func.max(Message.created_at)).where(
            (Message.customer_id == customer_id)
            | (Message.conversation_id.in_(conversation_ids))
        )
    )

    return {
        "conversation_count": session.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.customer_id == customer_id
            )
        ) or 0,
        "open_event_count": session.scalar(
            select(func.count(BusinessEvent.id)).where(
                BusinessEvent.customer_id == customer_id,
                BusinessEvent.status == "open"
            )
        ) or 0,
        "active_memory_count": session.scalar(
            select(func.count(CustomerMemory.id)).where(
                CustomerMemory.customer_id == customer_id,
                CustomerMemory.status == "active"
            )
        ) or 0,
        "last_activity_at": last_message_at,
    }


def _customer_to_dict(customer):
    return {
        "id": customer.id,
        "name": customer.name,
        "phone": customer.phone,
        "email": customer.email,
    }


def list_customers_with_stats(limit=100, offset=0):
    with SessionLocal() as session:
        customers = session.scalars(
            select(Customer)
            .order_by(Customer.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()

        return [
            {**_customer_to_dict(c), **_customer_stats(session, c.id)}
            for c in customers
        ]


def get_customer(customer_id):
    with SessionLocal() as session:
        customer = session.get(Customer, customer_id)

        if customer is None:
            return None

        return {
            **_customer_to_dict(customer),
            **_customer_stats(session, customer.id)
        }


def _conversation_to_dict(session, conversation):
    return {
        "id": conversation.id,
        "customer_id": conversation.customer_id,
        "channel": conversation.channel,
        "status": conversation.status,
        "created_at": conversation.created_at,
        "message_count": session.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation.id
            )
        ) or 0,
        "last_message_at": session.scalar(
            select(func.max(Message.created_at)).where(
                Message.conversation_id == conversation.id
            )
        ),
    }


def list_conversations(customer_id=None, limit=100, offset=0):
    with SessionLocal() as session:
        query = select(Conversation)

        if customer_id is not None:
            query = query.where(Conversation.customer_id == customer_id)

        conversations = session.scalars(
            query.order_by(Conversation.id.desc()).limit(limit).offset(offset)
        ).all()

        return [_conversation_to_dict(session, c) for c in conversations]


def get_conversation_details(conversation_id):
    with SessionLocal() as session:
        conversation = session.get(Conversation, conversation_id)

        if conversation is None:
            return None

        return _conversation_to_dict(session, conversation)


def get_conversation_messages(conversation_id, limit=200, offset=0):
    with SessionLocal() as session:
        messages = session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()

        return [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "customer_id": m.customer_id,
                "direction": m.direction,
                "content": m.content,
                "channel": m.channel,
                "created_at": m.created_at,
            }
            for m in messages
        ]


def get_customer_memory_history(customer_id):
    """All memories (active and superseded) with timestamps."""
    with SessionLocal() as session:
        memories = session.scalars(
            select(CustomerMemory)
            .where(CustomerMemory.customer_id == customer_id)
            .order_by(CustomerMemory.id.asc())
        ).all()

        return [
            {
                "id": m.id,
                "type": m.memory_type,
                "content": m.content,
                "confidence": m.confidence,
                "status": m.status,
                "source_message_id": m.source_message_id,
                "conversation_id": m.conversation_id,
                "superseded_by_id": m.superseded_by_id,
                "created_at": m.created_at,
                "updated_at": m.updated_at,
            }
            for m in memories
        ]


def get_customer_timeline_records(customer_id):
    """Raw records needed for the customer activity timeline."""
    with SessionLocal() as session:
        conversations = session.scalars(
            select(Conversation).where(
                Conversation.customer_id == customer_id
            )
        ).all()
        conversation_ids = [c.id for c in conversations]

        messages = session.scalars(
            select(Message).where(
                (Message.customer_id == customer_id)
                | (Message.conversation_id.in_(conversation_ids))
            )
        ).all()

        summaries = session.scalars(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id.in_(conversation_ids)
            )
        ).all()

        return {
            "conversations": [
                {"id": c.id, "channel": c.channel, "created_at": c.created_at}
                for c in conversations
            ],
            "messages": [
                {
                    "id": m.id,
                    "conversation_id": m.conversation_id,
                    "direction": m.direction,
                    "content": m.content,
                    "created_at": m.created_at,
                }
                for m in messages
            ],
            "summaries": [
                {
                    "conversation_id": s.conversation_id,
                    "summary": s.summary,
                    "last_message_id": s.last_message_id,
                    "updated_at": s.updated_at,
                }
                for s in summaries
            ],
        }
