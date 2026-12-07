
from database.operations import (
    create_conversation,
    save_message,
    get_conversation_summary
)

from agent.memory import update_conversation_memory

# Create a test conversation
conversation = create_conversation(channel="manual")
conversation_id = conversation["id"]

# Add messages
save_message(
    content="I need 500 sqft Statuario.",
    conversation_id=conversation_id,
    direction="inbound"
)

save_message(
    content="The price is 450 per sqft.",
    conversation_id=conversation_id,
    direction="outbound"
)

save_message(
    content="I will confirm tomorrow.",
    conversation_id=conversation_id,
    direction="inbound"
)

# Generate and save memory
result = update_conversation_memory(conversation_id)

print("\nUPDATED MEMORY:")
print(result)

# Verify database persistence
stored = get_conversation_summary(conversation_id)

print("\nMEMORY FROM DATABASE:")
print(stored)
