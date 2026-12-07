
import os
from dotenv import load_dotenv
from database.operations import (
    get_conversation_summary,
    get_unsummarized_messages,
    save_conversation_summary
)

from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    
)


def generate_summary(previous_summary, messages):

    conversation_text = ""

    for message in messages:
        conversation_text += (
            f"{message['direction']}: "
            f"{message['content']}\n"
        )

    prompt = f"""
You are a memory manager for an AI business assistant.

Your task is to maintain a concise summary of a customer conversation.

PREVIOUS SUMMARY:
{previous_summary or "No previous summary available."}

NEW MESSAGES:
{conversation_text}

Instructions:
1. Preserve important facts from the previous summary.
2. Incorporate important information from new messages.
3. Clearly distinguish customer statements from assistant statements.
4. Preserve order quantities, product names, dates and commitments.
5. Identify pending questions and unresolved matters.
6. Never convert an unconfirmed proposal into a confirmed order.
7. Do not invent information.

Return only the updated summary.
Keep it concise and structured.
"""

    response = llm.invoke(prompt)

    content = response.content

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts = [
            block["text"]
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
        ]

        return "\n".join(text_parts)



    raise TypeError(
        f"Unexpected Gemini response format: {type(content)}"
    )


def update_conversation_memory(conversation_id):

    # 1. Get existing summary
    existing = get_conversation_summary(conversation_id)

    previous_summary = (
        existing["summary"] if existing else ""
    )

    # 2. Get new messages
    messages = get_unsummarized_messages(conversation_id)

    if not messages:
        print("No new messages to summarize.")
        return previous_summary

    # 3. Generate updated summary
    updated_summary = generate_summary(
        previous_summary,
        messages
    )

    # 4. Identify the latest processed message
    last_message_id = messages[-1]["id"]

    previous_count = (
        existing["message_count"] if existing else 0
    )

    new_count = previous_count + len(messages)

    # 5. Save updated memory
    result = save_conversation_summary(
        conversation_id=conversation_id,
        summary_text=updated_summary,
        last_message_id=last_message_id,
        message_count=new_count
    )

    return result


#


from database.operations import (
    get_conversation_summary,
    get_recent_messages
)



from database.operations import (
    get_conversation,
    get_customer_memories
)

def build_conversation_context(conversation_id):

    # 1. Retrieve conversation summary
    stored = get_conversation_summary(conversation_id)

    summary = (
        stored["summary"]
        if stored else "No previous memory."
    )

    # 2. Retrieve recent messages
    recent_messages = get_recent_messages(
        conversation_id,
        limit=6
    )

    recent_context = ""

    for message in recent_messages:
        recent_context += (
            f"{message['direction']}: "
            f"{message['content']}\n"
        )

    # 3. Retrieve customer-level memories
    conversation = get_conversation(conversation_id)

    customer_context = "No stored customer memories."

    if conversation and conversation["customer_id"]:
        memories = get_customer_memories(
            conversation["customer_id"]
        )

        customer_context = "\n".join(
            f"- [{memory['type']}] {memory['content']}"
            for memory in memories
        )

    # 4. Combine context
    context = f"""
CUSTOMER CONVERSATION SUMMARY:

{summary}

RECENT CONVERSATION:

{recent_context}

STORED CUSTOMER MEMORIES:

{customer_context}
"""

    return context
