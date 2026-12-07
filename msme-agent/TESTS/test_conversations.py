
from database.operations import (
    create_conversation,
    get_conversation,
    save_message
)

# 1. Create a conversation
conversation = create_conversation(channel="manual")

conversation_id = conversation["id"]

print("CREATED CONVERSATION:", conversation)

# 2. Save messages inside this conversation
msg1 = save_message(
    content="I need 500 sqft Statuario.",
    conversation_id=conversation_id
)

msg2 = save_message(
    content="What is the price?",
    conversation_id=conversation_id
)

print("MESSAGE 1:", msg1)
print("MESSAGE 2:", msg2)

# 3. Retrieve the conversation
result = get_conversation(conversation_id)

print("RETRIEVED CONVERSATION:", result)
