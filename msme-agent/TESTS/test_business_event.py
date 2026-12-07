
from database.connection import SessionLocal
from database.models import (
    Customer,
    Conversation,
    Message,
    BusinessEvent
)

db = SessionLocal()

try:
    # Reuse an existing customer
    customer = db.query(Customer).first()

    if not customer:
        raise Exception("No customer found. Create a test customer first.")

    # Create a test conversation
    conversation = Conversation(
        customer_id=customer.id,
        channel="manual"
    )
    db.add(conversation)
    db.flush()

    # Create a source message
    message = Message(
        customer_id=customer.id,
        conversation_id=conversation.id,
        direction="inbound",
        content="I am interested in 300 sqft of Volakas White marble."
    )
    db.add(message)
    db.flush()

    # Create a business event
    event = BusinessEvent(
        customer_id=customer.id,
        conversation_id=conversation.id,
        source_message_id=message.id,
        event_type="product_enquiry",
        title="Customer interested in Volakas White",
        details='{"product": "Volakas White", "quantity_sqft": 300}',
        status="open",
        confidence=0.95
    )

    db.add(event)
    db.commit()

    print("Business event created successfully!")
    print("Event ID:", event.id)

    # Retrieve the event
    saved_event = db.query(BusinessEvent).filter_by(
        id=event.id
    ).first()

    print("\nRetrieved event:")
    print("Type:", saved_event.event_type)
    print("Title:", saved_event.title)
    print("Details:", saved_event.details)
    print("Customer:", saved_event.customer.name)

except Exception:
    db.rollback()
    raise

finally:
    db.close()
