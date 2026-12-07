"""Actions backed by the mock connector."""
import json

from pydantic import BaseModel, ConfigDict, Field

from actions.registry import ActionDefinition, register
from integrations.connectors.mock.connector import MockConnector  # noqa: F401 (registers connector first)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoInput(_Strict):
    pass


class CreateNoteInput(_Strict):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)


class SendMessageInput(_Strict):
    to: str = Field(min_length=1, max_length=100, description="Recipient in the mock system")
    body: str = Field(min_length=1, max_length=2000)


class CheckInventoryInput(_Strict):
    product: str = Field(min_length=1, max_length=100)


class ReplyToCustomerInput(_Strict):
    conversation_id: int
    body: str = Field(min_length=1, max_length=2000)
    rationale: str = Field(default="", max_length=1000, description="Why this reply; not sent")


def _send_reply(connector, kind, operation, params, idempotency_key):
    payload = {"to": f"conversation:{params.conversation_id}", "body": params.body}
    return connector.write("send_message", payload, idempotency_key)


def _record_reply(session, action, result):
    """Append the verified reply to the conversation history (same transaction)."""
    from database.models import Conversation, Message

    params = json.loads(action.input)
    conversation = session.get(Conversation, params["conversation_id"])
    if conversation is None:
        raise ValueError("Conversation no longer exists.")
    session.add(Message(
        content=params["body"],
        customer_id=conversation.customer_id,
        conversation_id=conversation.id,
        direction="outbound",
        channel="mock",
        intent="agent_reply",
    ))


register(ActionDefinition(
    name="mock.check_inventory",
    description="Look up current stock for a product in the mock inventory system (read-only).",
    input_model=CheckInventoryInput,
    provider="mock",
    operation="check_inventory",
    requires_approval=False,
    # Explicitly permitted low-risk read: agents may run it without approval.
    default_agent_mode="autonomous",
    autonomy_allowed=True,
))

register(ActionDefinition(
    name="mock.reply_to_customer",
    description="Send a reply to the customer in a conversation via the mock channel (simulated).",
    input_model=ReplyToCustomerInput,
    provider="mock",
    operation="send_message",
    execute=_send_reply,
    on_success=_record_reply,
    # Owner approval by default; the owner may opt in to autonomous replies.
    autonomy_allowed=True,
))

register(ActionDefinition(
    name="mock.list_contacts",
    description="List contacts from the mock system (read-only).",
    input_model=NoInput,
    provider="mock",
    operation="list_contacts",
    requires_approval=False,
))

register(ActionDefinition(
    name="mock.create_note",
    description="Create a note in the mock system.",
    input_model=CreateNoteInput,
    provider="mock",
    operation="create_note",
))

register(ActionDefinition(
    name="mock.send_message",
    description="Send a message through the mock system (simulated; nothing is delivered).",
    input_model=SendMessageInput,
    provider="mock",
    operation="send_message",
))
