from agent.customer_memory import (
    consolidate_customer_memories,
    MemoryFact
)

existing_memories = [
    {
        "id": 100,
        "type": "preference",
        "content": "Customer prefers premium Italian marble."
    }
]

new_memories = [
    MemoryFact(
        memory_type="preference",
        content="Customer prefers premium Italian marble.",
        source_message_id=1000,
        confidence=1.0
    )
]

decisions = consolidate_customer_memories(
    customer_id=4,
    new_memories=new_memories,
    existing_memories=existing_memories
)

print("\nSCENARIO 1:")
print(decisions)