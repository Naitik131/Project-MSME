from agent.memory import build_conversation_context

conversation_id = 3  # Use your existing conversation ID

context = build_conversation_context(conversation_id)

print("\nRETRIEVED CONTEXT:\n")
print(context)