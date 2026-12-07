
from agent.conversation import handle_message

conversation_id = 3

print("MSME AI Agent Started!")
print("Type 'exit' to stop.\n")

while True:
    user_input = input("You: ")

    if user_input.lower() == "exit":
        break

    try:
        result = handle_message(
            conversation_id=conversation_id,
            user_message=user_input
        )

        print("\nAgent:", result["response"], "\n")

    except Exception as e:
        print("\nError:", e)
