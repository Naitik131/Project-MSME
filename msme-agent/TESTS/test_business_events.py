"""Local DB tests for business events. No Gemini calls.

Run: .venv/bin/python -m unittest test_business_events -v
"""
import os
import tempfile
import unittest
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import database.operations as ops
from database.connection import Base
import database.models  # noqa: F401  (registers tables)
from agent.business_event import (
    BusinessEventFact,
    EventDetails,
    store_business_events,
)


class BusinessEventTests(unittest.TestCase):

    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine(f"sqlite:///{self.db_path}")
        Base.metadata.create_all(self.engine)
        TestSession = sessionmaker(bind=self.engine, autoflush=False)
        self.patcher = mock.patch.object(ops, "SessionLocal", TestSession)
        self.patcher.start()

        self.customer = ops.add_customer("Test Co", "9000000001")
        self.other = ops.add_customer("Other Co", "9000000002")
        self.conv = ops.create_conversation(self.customer["id"])
        self.msg = ops.save_message(
            "Do you have 300 sqft of Volakas White?",
            customer_id=self.customer["id"],
            conversation_id=self.conv["id"],
        )

    def tearDown(self):
        self.patcher.stop()
        self.engine.dispose()
        os.remove(self.db_path)

    def _save(self, **overrides):
        args = dict(
            customer_id=self.customer["id"],
            conversation_id=self.conv["id"],
            source_message_id=self.msg["id"],
            event_type="product_enquiry",
            title="Enquiry for Volakas White",
            details={"product": "Volakas White", "quantity": 300},
            confidence=0.9,
        )
        args.update(overrides)
        return ops.save_business_event(**args)

    def test_save_preserves_ids_and_details(self):
        event = self._save()
        self.assertTrue(event["created"])
        self.assertEqual(event["customer_id"], self.customer["id"])
        self.assertEqual(event["conversation_id"], self.conv["id"])
        self.assertEqual(event["source_message_id"], self.msg["id"])
        self.assertEqual(event["event_type"], "product_enquiry")
        self.assertEqual(event["details"]["quantity"], 300)

    def test_duplicate_prevented(self):
        first = self._save()
        second = self._save(title="Different wording", details={"product": " volakas white "})
        self.assertFalse(second["created"])
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(ops.get_conversation_events(self.conv["id"])), 1)

    def test_enquiry_and_order_are_distinct(self):
        self._save()
        order = self._save(event_type="order_confirmation", title="Order")
        self.assertTrue(order["created"])
        types = {e["event_type"] for e in ops.get_customer_events(self.customer["id"])}
        self.assertEqual(types, {"product_enquiry", "order_confirmation"})

    def test_different_products_same_message_allowed(self):
        self._save()
        other = self._save(details={"product": "Statuario"})
        self.assertTrue(other["created"])

    def test_invalid_event_type_rejected(self):
        with self.assertRaises(ValueError):
            self._save(event_type="order_maybe")

    def test_missing_message_rejected(self):
        with self.assertRaises(ValueError):
            self._save(source_message_id=99999)

    def test_wrong_conversation_rejected(self):
        conv2 = ops.create_conversation(self.customer["id"])
        with self.assertRaises(ValueError):
            self._save(conversation_id=conv2["id"])

    def test_wrong_customer_rejected(self):
        with self.assertRaises(ValueError):
            self._save(customer_id=self.other["id"])

    def test_retrieval_functions(self):
        self._save()
        self._save(event_type="quotation_request", title="Quote requested")
        self.assertEqual(len(ops.get_customer_events(self.customer["id"])), 2)
        self.assertEqual(
            len(ops.get_customer_events(self.customer["id"], "quotation_request")), 1
        )
        self.assertEqual(len(ops.get_conversation_events(self.conv["id"])), 2)
        self.assertEqual(ops.get_customer_events(self.other["id"]), [])

    def test_store_business_events_from_pydantic(self):
        fact = BusinessEventFact(
            event_type="product_enquiry",
            title="Enquiry for Volakas White",
            source_message_id=self.msg["id"],
            details=EventDetails(product="Volakas White", quantity=300, unit="sqft"),
            confidence=0.9,
        )
        saved = store_business_events(self.customer["id"], self.conv["id"], [fact, fact])
        self.assertTrue(saved[0]["created"])
        self.assertFalse(saved[1]["created"])
        # None-valued details are not stored
        self.assertNotIn("amount", saved[0]["details"])


if __name__ == "__main__":
    unittest.main()
