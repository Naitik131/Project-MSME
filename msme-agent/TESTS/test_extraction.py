
from agent.customer_memory import extract_customer_memories


messages = [
    {
        "id": 101,
        "direction": "inbound",
        "content": "I no longer prefer premium Italian marble. I now prefer Turkish marble."
    }
]


memories = extract_customer_memories(messages)

for memory in memories:
    print(memory.model_dump())

