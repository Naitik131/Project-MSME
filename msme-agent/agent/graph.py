
import os
from urllib import response

from dotenv import load_dotenv

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.prebuilt import ToolNode, tools_condition

from tools.inventory import get_product_stock
from tools.customers import find_customer
from agent.memory import build_conversation_context


# 1. Load environment variables
load_dotenv()

if not os.getenv("GOOGLE_API_KEY"):
    raise ValueError("GOOGLE_API_KEY is missing from .env")


# 2. Initialize Gemini
llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    
)


# 3. Register available tools
tools = [
    get_product_stock,
    find_customer
]


# 4. Give tools to Gemini
llm_with_tools = llm.bind_tools(tools)


# 5. Define the LLM node
def call_llm(state: MessagesState):

    response = llm_with_tools.invoke(
        state["messages"]
    )

    return {"messages": [response]}


# 6. Build the LangGraph
builder = StateGraph(MessagesState)

builder.add_node("llm", call_llm)

builder.add_node(
    "tools",
    ToolNode(tools)
)


# 7. Define graph connections
builder.add_edge(START, "llm")

builder.add_conditional_edges(
    "llm",
    tools_condition,
    {
        "tools": "tools",
        END: END
    }
)

builder.add_edge("tools", "llm")


# 8. Compile graph
agent = builder.compile()


# 9. Function to run the agent

def run_agent(user_message: str, conversation_id: int):

    # Retrieve persistent context
    memory_context = build_conversation_context(conversation_id)

    system_prompt = f"""
    You are an AI business assistant for a marble business.

    You can check product inventory and find registered customers.

    CONVERSATION MEMORY:
    {memory_context}

    Rules:
    1. Use tools whenever actual business records are needed.
    2. Never invent stock, prices or customer information.
    3. Say if a product or customer is not found.
    4. Use conversation memory to understand references
       such as "it", "that order" and "the previous price".
    5. Memory provides conversational context, not verified
       business records.
    6. Always use database tools to verify current business data.
    7. Be concise and helpful.
    """

    result = agent.invoke({
        "messages": [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_message)
        ]
    })

    response = result["messages"][-1]

    return response.text
