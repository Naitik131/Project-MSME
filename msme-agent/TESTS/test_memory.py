
from agent.memory import generate_summary

previous_summary = """
Customer is interested in 500 sqft Statuario.
Order is not confirmed.
"""

messages = [
    {
        "direction": "inbound",
        "content": "Can you deliver next Monday?"
    },
    {
        "direction": "outbound",
        "content": "I will check delivery availability."
    },
    {
        "direction": "inbound",
        "content": "Okay, let me know."
    }
]

summary = generate_summary(previous_summary, messages)

print("\nUPDATED MEMORY:\n")
print(summary)
