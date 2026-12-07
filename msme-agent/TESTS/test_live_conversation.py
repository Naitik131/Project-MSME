
from database.operations import (
    add_customer,
    create_conversation,
    get_customer_memories
    
)
from database.operations import add_customer, get_customer_by_phone

from agent.conversation import handle_message

customer = get_customer_by_phone("9000000001")

if not customer:
    customer = add_customer(
        name="Rahul Sharma",
        phone="9000000001"
    )

customer_id = customer["id"]

# 2. Create a conversation linked to this customer
conversation = create_conversation(
    customer_id=customer_id,
    channel="manual"
)

conversation_id = conversation["id"]

print("Customer ID:", customer_id)
print("Conversation ID:", conversation_id)


# 3. Interactive conversation
print("\nStart chatting. Type exit to stop.\n")

while True:

    user_input = input("Customer: ")

    if user_input.lower() == "exit":
        break

    try:
        result = handle_message(
            conversation_id=conversation_id,
            user_message=user_input
        )

        print("\nAssistant:", result["response"])

        print("\nAll active customer memories:")

        for memory in get_customer_memories(customer["id"]):
            print(f"- [{memory['type']}] {memory['content']}")

        print("\n" + "-" * 50)

    except Exception as e:
        print("ERROR:", e)


# 4. Display persistent memories
print("\nFINAL CUSTOMER MEMORY:")

memories = get_customer_memories(customer_id)

for memory in memories:
    print(memory)
