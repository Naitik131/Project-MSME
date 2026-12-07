
from sqlalchemy import event
from sqlalchemy.orm import Session

from database.connection import SessionLocal
from database.models import CustomerMemory
from database.operations import update_customer_memory_atomic


# 1. Find an existing active preference
with SessionLocal() as session:
    old_memory = (
        session.query(CustomerMemory)
        .filter(
            CustomerMemory.customer_id == 4,
            CustomerMemory.memory_type == "preference",
            CustomerMemory.status == "active"
        )
        .first()
    )

    old_memory_id = old_memory.id
    customer_id = old_memory.customer_id

print("Testing old memory:", old_memory_id)


# 2. Define a failure that occurs before the old memory
#    is updated in the database.
def simulate_failure(session, flush_context, instances):
    for obj in session.dirty:
        if (
            isinstance(obj, CustomerMemory)
            and obj.status == "superseded"
        ):
            raise RuntimeError("Simulated database failure")


# 3. Register the temporary test event
event.listen(Session, "before_flush", simulate_failure)

try:
    update_customer_memory_atomic(
        old_memory_id=old_memory_id,
        customer_id=customer_id,
        conversation_id=None,
        memory_type="preference",
        content="Customer prefers rollback-test marble.",
        confidence=1.0
    )

except RuntimeError as error:
    print("\nEXPECTED FAILURE:", error)

finally:
    event.remove(Session, "before_flush", simulate_failure)


# 4. Verify database state after rollback
with SessionLocal() as session:

    old_memory = session.get(
        CustomerMemory,
        old_memory_id
    )

    new_memory = (
        session.query(CustomerMemory)
        .filter(
            CustomerMemory.customer_id == customer_id,
            CustomerMemory.content ==
            "Customer prefers rollback-test marble."
        )
        .first()
    )

    print("\nROLLBACK VERIFICATION:")
    print("Old memory status:", old_memory.status)
    print("New memory exists:", new_memory is not None)

    assert old_memory.status == "active"
    assert new_memory is None

print("\nATOMIC ROLLBACK TEST PASSED")
