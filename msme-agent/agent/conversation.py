import logging

from agent.graph import run_agent
from database.operations import (
    save_message,
    get_conversation,
    get_conversation_summary,
)
from services.intelligence import process_conversation

logger = logging.getLogger("msme.conversation")


def handle_message(conversation_id: int, user_message: str):

    conversation = get_conversation(conversation_id)

    if conversation is None:
        raise ValueError(f"Conversation {conversation_id} not found.")

    customer_id = conversation["customer_id"]

    # 1. Save inbound message (kept even if later steps fail)
    inbound = save_message(
        content=user_message,
        customer_id=customer_id,
        conversation_id=conversation_id,
        direction="inbound"
    )

    # 2. Run the agent
    response = run_agent(
        user_message=user_message,
        conversation_id=conversation_id
    )

    # 3. Save outbound message
    outbound = save_message(
        content=response,
        customer_id=customer_id,
        conversation_id=conversation_id,
        direction="outbound"
    )

    # 4. Intelligence pipeline: summary, customer memory, business events.
    #    Component failures are contained and reported, never raised.
    try:
        intelligence = process_conversation(
            conversation_id,
            new_message_ids=[inbound["id"], outbound["id"]]
        )
    except Exception as exc:
        logger.exception("Intelligence processing failed")
        intelligence = {"status": "failed", "error": type(exc).__name__}

    return {
        "response": response,
        "conversation_memory": get_conversation_summary(conversation_id),
        "customer_memories": (
            intelligence.get("components", {}).get("memory")
        ),
        "intelligence": intelligence,
    }
