
from database.operations import (
    add_customer,
    save_customer_memory,
    get_customer_memories
)

# Create a test customer
customer = add_customer(
    name="Test Customer",
    phone="9999999999"
)

customer_id = customer["id"]

# Save a preference
result = save_customer_memory(
    customer_id=customer_id,
    memory_type="preference",
    content="Prefers premium marble",
    confidence=0.95
)

print("SAVE RESULT:", result)

# Try saving the same memory again
duplicate = save_customer_memory(
    customer_id=customer_id,
    memory_type="preference",
    content="Prefers premium marble",
    confidence=0.95
)

print("DUPLICATE RESULT:", duplicate)

# Retrieve all customer memories
memories = get_customer_memories(customer_id)

print("\nCUSTOMER MEMORIES:")
print(memories)

