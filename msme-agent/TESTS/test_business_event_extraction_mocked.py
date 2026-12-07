"""Mocked extraction tests. Gemini is never imported or called.

Run: .venv/bin/python -m unittest test_business_event_extraction_mocked -v
"""
import sys
import types
import unittest
from unittest import mock

from agent.business_event import (
    BusinessEventExtraction,
    BusinessEventFact,
    EventDetails,
    extract_business_events,
)


def run_extraction(messages, facts):
    """Run extract_business_events with a fake LLM returning `facts`."""
    fake_llm = mock.MagicMock()
    structured = fake_llm.with_structured_output.return_value
    structured.invoke.return_value = BusinessEventExtraction(events=facts)
    fake_module = types.SimpleNamespace(llm=fake_llm)

    with mock.patch.dict(sys.modules, {"agent.memory": fake_module}):
        events = extract_business_events(messages)

    prompt = structured.invoke.call_args.args[0]
    return events, prompt


def fact(event_type, msg_id, confidence, title="t", **details):
    return BusinessEventFact(
        event_type=event_type,
        title=title,
        source_message_id=msg_id,
        details=EventDetails(**details),
        confidence=confidence,
    )


class ExtractionGuardTests(unittest.TestCase):

    def test_ambiguous_booking_downgraded(self):
        msgs = [{"id": 1, "direction": "inbound",
                 "content": "Can you book 200 sqft of Statuario if available?"}]
        events, _ = run_extraction(msgs, [
            fact("order_confirmation", 1, 0.6, title="Order for Statuario",
                 product="Statuario", quantity=200)
        ])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "product_enquiry")
        self.assertTrue(events[0].title.startswith("[Unconfirmed]"))

    def test_explicit_order_confirmation_kept(self):
        msgs = [{"id": 2, "direction": "inbound",
                 "content": "I confirm the order for 200 sqft of Statuario."}]
        events, _ = run_extraction(msgs, [
            fact("order_confirmation", 2, 0.95, product="Statuario",
                 quantity=200, unit="sqft")
        ])
        self.assertEqual(events[0].event_type, "order_confirmation")
        self.assertEqual(events[0].details.quantity, 200)
        self.assertEqual(events[0].details.product, "Statuario")

    def test_payment_commitment_vs_received(self):
        msgs = [
            {"id": 3, "direction": "inbound",
             "content": "I will pay the advance tomorrow."},
            {"id": 4, "direction": "inbound",
             "content": "I have transferred Rs 50,000 advance today."},
        ]
        events, _ = run_extraction(msgs, [
            fact("payment_commitment", 3, 0.9, date="tomorrow"),
            fact("payment_received", 4, 0.92, amount=50000, currency="INR"),
        ])
        by_id = {e.source_message_id: e for e in events}
        self.assertEqual(by_id[3].event_type, "payment_commitment")
        self.assertEqual(by_id[3].details.date, "tomorrow")
        self.assertEqual(by_id[4].event_type, "payment_received")
        self.assertEqual(by_id[4].details.amount, 50000)  # "50,000" matched

    def test_low_confidence_payment_received_downgraded(self):
        msgs = [{"id": 5, "direction": "inbound",
                 "content": "Payment should be done by my accountant."}]
        events, _ = run_extraction(msgs, [fact("payment_received", 5, 0.6)])
        self.assertEqual(events[0].event_type, "payment_commitment")

    def test_unsupported_details_removed(self):
        msgs = [{"id": 6, "direction": "inbound",
                 "content": "Do you have Volakas White? Need 300 sqft."}]
        events, _ = run_extraction(msgs, [
            fact("product_enquiry", 6, 0.9,
                 product="Volakas White", quantity=300,        # supported
                 amount=45000, date="next Monday",              # invented
                 notes="Customer likely a builder")             # kept by code; prompt forbids
        ])
        d = events[0].details
        self.assertEqual(d.product, "Volakas White")
        self.assertEqual(d.quantity, 300)
        self.assertIsNone(d.amount)
        self.assertIsNone(d.date)

    def test_invented_product_removed(self):
        msgs = [{"id": 7, "direction": "inbound",
                 "content": "Send me your marble price list."}]
        events, _ = run_extraction(msgs, [
            fact("quotation_request", 7, 0.8, product="Statuario")
        ])
        self.assertIsNone(events[0].details.product)

    def test_low_confidence_and_unknown_source_dropped(self):
        msgs = [{"id": 8, "direction": "inbound", "content": "ok thanks"}]
        events, _ = run_extraction(msgs, [
            fact("follow_up", 8, 0.3),
            fact("product_enquiry", 999, 0.9),
        ])
        self.assertEqual(events, [])

    def test_prompt_contains_reliability_rules(self):
        msgs = [{"id": 9, "direction": "inbound", "content": "hello"}]
        _, prompt = run_extraction(msgs, [])
        for rule in ("ORDER CONFIRMATION RULES", "can you book",
                     "CONFIDENCE CALIBRATION", "DETAIL RULES (NO INVENTION)",
                     "Never put assumptions"):
            self.assertIn(rule, prompt)


if __name__ == "__main__":
    unittest.main()
