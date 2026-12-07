
from agent.customer_memory import (
    extract_customer_memories,
    store_customer_memories
)

from database.operations import (
    add_customer,
    get_customer_memories
)

# Create test customer
customer = add_customer(
    name="Memory Test Customer",
    phone="8888888888"
)

customer_id = customer["id"]

conversation_id = 3

messages = [
    {
        "id": 101,
        "direction": "inbound",
        "content": "I generally prefer premium Italian marble."
    },
    {
        "id": 102,
        "direction": "inbound",
        "content": "I am interested in 500 sqft Statuario."
    },
    {
        "id": 103,
        "direction": "inbound",
        "content": "I will confirm the order tomorrow."
    }
]

# Extract memories
memories = extract_customer_memories(messages)

# Store memories
stored = store_customer_memories(
    customer_id=customer_id,
    conversation_id=conversation_id,
    memories=memories
)

print("\nSTORAGE RESULTS:")
print(stored)

# Retrieve from database
result = get_customer_memories(customer_id)

print("\nPERSISTENT CUSTOMER MEMORY:")
for item in result:
    print(item)
