
from typing import Literal
from unittest import result

from pydantic import BaseModel, Field
from agent.memory import llm
from database.operations import save_customer_memory
from database.operations import get_customer_memories
from database.operations import (
    save_customer_memory,
    get_customer_memory_by_id,
    supersede_customer_memory
)


from database.operations import update_customer_memory_atomic

class MemoryFact(BaseModel):
    memory_type: Literal[
        "preference",
        "interest",
        "commitment",
        "context"
    ]

    content: str

    source_message_id: int

    confidence: float = Field(
        ge=0.0,
        le=1.0
    )


class MemoryExtraction(BaseModel):
    memories: list[MemoryFact]



class MemoryDecision(BaseModel):
    new_memory_index: int

    action: Literal[
        "add",
        "update",
        "no_change"
    ]

    existing_memory_id: int | None = None

    reason: str


class MemoryConsolidation(BaseModel):
    decisions: list[MemoryDecision]


def extract_customer_memories(messages):

    prompt = f"""


You are a structured customer memory extraction system
for an AI assistant used by Indian MSMEs.

Your job is to extract concise, atomic and durable facts
from the supplied conversation messages.

MESSAGES:
{messages}

ALLOWED MEMORY TYPES:

1. preference:
   A customer's explicitly stated preferences and choices.

2. interest:
   Products or services the customer is considering or interested in.

3. commitment:
   Explicit commitments made by the customer or business.
   Clearly identify who made the commitment.

4. context:
   Useful background information about the customer.

CORE EXTRACTION RULES:

- Extract only facts explicitly supported by messages.
- Never invent or assume customer preferences.
- Do not treat an inquiry as a confirmed purchase.
- Do not extract temporary small talk.
- Preserve quantities, product names and dates when relevant.
- Every memory must reference an actual source_message_id.
- Do not create duplicate facts within one extraction.
- Return an empty list if no useful memories exist.

ATOMIC MEMORY RULES:

1. Each memory must express exactly one independent fact.
2. Keep memories concise and self-contained.
3. Avoid combining multiple facts using "and", "but" or
   similar connecting words.
4. Do not include unnecessary conversational wording.
5. Preserve the original meaning without adding interpretation.

PREFERENCE CHANGE RULES:

When a customer explicitly changes a preference:

Example:
"I no longer prefer premium Italian marble.
I now prefer Turkish marble."

Extract:
- memory_type: preference
- content: "Customer prefers Turkish marble."

Do NOT extract:
"Customer no longer prefers Italian marble and now
prefers Turkish marble."

Additional rules:
- Extract the new preference as a positive statement.
- Do not independently create a negative preference memory.
- Do not infer a preference change from mere interest.
- Do not treat a temporary consideration as a permanent preference.

SOURCE RULES:

1. Inbound messages are from customers.
2. Outbound messages are from the assistant/business.
3. Never infer customer preferences from assistant messages.
4. Preferences and interests must be supported by inbound messages.
5. Commitments can originate from either direction.
6. Clearly identify who made each commitment.
7. Source IDs must correspond to actual supplied messages.
8. Never extract a confirmed order from an unconfirmed discussion.

Return structured memories only.
"""

    structured_llm = llm.with_structured_output(
        MemoryExtraction
    )

    result = structured_llm.invoke(prompt)

    return result.memories


def store_customer_memories(
    customer_id,
    conversation_id,
    memories
):
    saved_memories = []

    for memory in memories:

        result = save_customer_memory(
            customer_id=customer_id,
            conversation_id=conversation_id,
            memory_type=memory.memory_type,
            content=memory.content,
            source_message_id=memory.source_message_id,
            confidence=memory.confidence
        )

        saved_memories.append(result)

    return saved_memories





def consolidate_customer_memories(customer_id, new_memories, existing_memories=None):

    # 1. Retrieve existing active memories
    if existing_memories is None:
        existing_memories = get_customer_memories(customer_id)

    if not new_memories:
        return []

    if not existing_memories:
        return [
            {
                "new_memory_index": i,
                "action": "add",
                "existing_memory_id": None,
                "reason": "No existing memory to compare."
            }
            for i in range(len(new_memories))
        ]

    # 2. Prepare comparison data
    existing_data = [
        {
            "id": memory["id"],
            "type": memory["type"],
            "content": memory["content"]
        }
        for memory in existing_memories
    ]

    new_data = [
        {
            "index": i,
            "type": memory.memory_type,
            "content": memory.content
        }
        for i, memory in enumerate(new_memories)
    ]

    # 3. Ask Gemini to compare
   
    prompt = f"""
You are an intelligent customer memory consolidation engine
for an AI assistant used by Indian MSMEs.

Your task is to compare new customer facts with existing
active customer memories and decide whether each new fact
should be added, updated or ignored.

EXISTING MEMORIES:
{existing_data}

NEW MEMORIES:
{new_data}

ALLOWED ACTIONS:

1. ADD
Use when the new fact contains genuinely new information
that is not represented by existing memories.

2. UPDATE
Use when the new fact explicitly corrects, refines or
replaces an existing memory of the same type.

3. NO_CHANGE
Use when an existing memory already captures the same
information and the new fact adds nothing meaningful.

IMPORTANT CONSOLIDATION RULES:

1. Never merge different memory types.
2. A product interest is not the same as a preference.
3. Do not assume two facts are duplicates just because
   they mention the same product.
4. Preserve quantities, dates and other meaningful details.
5. Do not treat an inquiry as a confirmed purchase.
6. Never assume a preference has changed without explicit
   evidence from the new memory.
7. Do not update unrelated memories.
8. Every new memory index must receive exactly one decision.
9. Never invent memory IDs.
10. Prefer the most specific matching existing memory.

PREFERENCE CHANGE RULES:

When a new preference explicitly replaces an old preference,
choose UPDATE.

Example:

Existing:
ID 5: Customer prefers premium Italian marble.

New:
Index 0: Customer prefers Turkish marble.

Correct decision:
{{
    "new_memory_index": 0,
    "action": "update",
    "existing_memory_id": 5,
    "reason": "Customer explicitly changed their preference."
}}

Do not choose ADD in this situation.

However, if the customer says:
"I am also interested in Turkish marble."

This does NOT necessarily replace their Italian marble
preference. Choose ADD if it represents new information.

MEMORY TYPE RULES:

- UPDATE must reference an existing memory of the same type.
- NO_CHANGE must reference an existing memory that captures
  the same fact.
- ADD must have existing_memory_id set to null.

DECISION VALIDATION:

For every new memory:
- Return exactly one decision.
- Use its original new_memory_index.
- For UPDATE and NO_CHANGE, use a valid existing memory ID.
- For ADD, use null as existing_memory_id.

Return structured decisions only.
"""

    structured_llm = llm.with_structured_output(
        MemoryConsolidation
    )

    result = structured_llm.invoke(prompt)
    existing_ids = {
    memory["id"] for memory in existing_data
}

    for decision in result.decisions:

        if decision.action in ("update", "no_change"):
            if decision.existing_memory_id not in existing_ids:
                raise ValueError(
                f"Invalid existing memory ID: "
                f"{decision.existing_memory_id}"
            )

        if decision.action == "add":
            if decision.existing_memory_id is not None:
                raise ValueError(
                    "ADD decisions must not reference existing memories."
            )

     


    return [
        decision.model_dump()
        for decision in result.decisions
    ]





def execute_memory_decisions(
    customer_id,
    conversation_id,
    new_memories,
    decisions
):

    results = []

    for decision in decisions:

        index = decision["new_memory_index"]

        if index < 0 or index >= len(new_memories):
            raise ValueError("Invalid memory index.")

        memory = new_memories[index]

        action = decision["action"]
        existing_id = decision["existing_memory_id"]

        # ADD
        if action == "add":

            result = save_customer_memory(
                customer_id=customer_id,
                conversation_id=conversation_id,
                memory_type=memory.memory_type,
                content=memory.content,
                source_message_id=memory.source_message_id,
                confidence=memory.confidence
            )

            results.append(result)

        # NO CHANGE
        elif action == "no_change":

            existing = get_customer_memory_by_id(existing_id)

            if (
                existing is None
                or existing["customer_id"] != customer_id
                or existing["status"] != "active"
                or existing["type"] != memory.memory_type
            ):
                raise ValueError("Invalid NO_CHANGE reference.")

            results.append({
                "action": "no_change",
                "memory_id": existing_id
            })

        # UPDATE
        elif decision["action"] == "update":

            old_memory = get_customer_memory_by_id(
                decision["existing_memory_id"]
            )
        
            if not old_memory:
                raise ValueError("Existing memory not found.")
        
            if old_memory["customer_id"] != customer_id:
                raise ValueError("Customer ID mismatch.")
        
            if old_memory["status"] != "active":
                raise ValueError("Memory is not active.")
        
            new_memory = new_memories[index]
        
            if old_memory["type"] != new_memory.memory_type:
                raise ValueError("Memory types must match.")
        
            result = update_customer_memory_atomic(
                old_memory_id=old_memory["id"],
                customer_id=customer_id,
                conversation_id=conversation_id,
                memory_type=new_memory.memory_type,
                content=new_memory.content,
                source_message_id=new_memory.source_message_id,
                confidence=new_memory.confidence
            )
        
            results.append(result)

        else:
            raise ValueError(f"Unknown action: {action}")

    return results
