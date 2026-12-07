"""Live Gemini test for extract_business_events(). Makes exactly ONE API call.

No database reads/writes: messages are in-memory dicts and nothing is stored.

Run: .venv/bin/python test_business_event_extraction_live.py
"""
import json

from agent.business_event import extract_business_events

MESSAGES = [
    {
        "id": 101,
        "direction": "inbound",
        "content": "Hi, do you have 300 sqft of Volakas White in stock? "
                   "Please send me a quotation for it.",
    },
    {
        "id": 102,
        "direction": "inbound",
        "content": "Also, please confirm my order for 200 sqft of Statuario. "
                   "Go ahead and book it.",
    },
    {
        "id": 103,
        "direction": "inbound",
        "content": "I will pay the advance tomorrow.",
    },
]


def main():
    events = extract_business_events(MESSAGES)  # the single Gemini call

    print(json.dumps([e.model_dump(exclude_none=True) for e in events], indent=2))

    # Note: extract_business_events() already drops events with unknown
    # source IDs; this re-checks the returned output explicitly.
    valid_ids = {m["id"] for m in MESSAGES}
    bad = [e for e in events if e.source_message_id not in valid_ids]
    assert not bad, f"Invalid source_message_id values: {bad}"
    print(f"\nOK: all {len(events)} events reference supplied messages {sorted(valid_ids)}")

    # Informational distinction checks (no extra API calls)
    by_msg = {}
    for e in events:
        by_msg.setdefault(e.source_message_id, set()).add(e.event_type)
    for msg_id, types in sorted(by_msg.items()):
        print(f"  message {msg_id}: {sorted(types)}")

    if "order_confirmation" in by_msg.get(101, set()):
        print("WARNING: enquiry message 101 was classified as an order.")
    if "payment_received" in by_msg.get(103, set()):
        print("WARNING: payment promise 103 was classified as received.")


if __name__ == "__main__":
    main()
