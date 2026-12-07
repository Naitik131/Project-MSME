"""FastAPI + timeline tests. Temp SQLite, mocked AI, no Gemini.

Run: .venv/bin/python -m unittest test_api -v
"""
import logging
import unittest

from fastapi.testclient import TestClient

from temp_db import TempDatabase, install_fake_agent_memory

install_fake_agent_memory()

import database.operations as ops  # noqa: E402
from api.app import app, get_ai_components  # noqa: E402
from services.timeline import (  # noqa: E402
    CustomerNotFoundError,
    build_customer_timeline,
)
from test_intelligence_pipeline import FakeAI  # noqa: E402


class ApiTestBase(unittest.TestCase):

    def setUp(self):
        self.db = TempDatabase().start()
        self.ai = FakeAI()
        app.dependency_overrides[get_ai_components] = self.ai.components
        self.client = TestClient(app, raise_server_exceptions=False)

        self.customer = ops.add_customer("Sharma Builders", "9100000001")
        self.conv = ops.create_conversation(self.customer["id"])
        cid, conv_id = self.customer["id"], self.conv["id"]
        self.m1 = ops.save_message("Do you have 300 sqft of Volakas White?",
                                   customer_id=cid, conversation_id=conv_id)
        self.m2 = ops.save_message("Yes, it is in stock.", customer_id=cid,
                                   conversation_id=conv_id, direction="outbound")
        self.m3 = ops.save_message("Please confirm the order for 200 sqft of Statuario.",
                                   customer_id=cid, conversation_id=conv_id)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.db.stop()

    def process(self, **body):
        return self.client.post(f"/conversations/{self.conv['id']}/process", json=body or None)


class TimelineTests(ApiTestBase):

    def test_timeline_combines_sources_chronologically(self):
        self.process()
        items = build_customer_timeline(self.customer["id"])

        types = {i["item_type"] for i in items}
        self.assertEqual(types, {"conversation_started", "message", "business_event",
                                 "memory", "conversation_summary"})
        stamps = [i["timestamp"] for i in items]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(items[0]["item_type"], "conversation_started")

        for item in items:
            self.assertEqual(item["conversation_id"], self.conv["id"])
        events = [i for i in items if i["item_type"] == "business_event"]
        self.assertEqual({e["message_id"] for e in events}, {self.m1["id"], self.m3["id"]})
        self.assertTrue(all(e["event_id"] for e in events))
        memories = [i for i in items if i["item_type"] == "memory"]
        self.assertTrue(all(m["memory_id"] and m["message_id"] for m in memories))

    def test_timeline_filters_and_limit(self):
        self.process()
        no_msgs = build_customer_timeline(self.customer["id"], include_messages=False)
        self.assertNotIn("message", {i["item_type"] for i in no_msgs})
        only_events = build_customer_timeline(self.customer["id"], item_types=["business_event"])
        self.assertEqual({i["item_type"] for i in only_events}, {"business_event"})
        self.assertEqual(len(build_customer_timeline(self.customer["id"], limit=2)), 2)

    def test_timeline_does_not_create_records(self):
        self.process()
        before = len(ops.get_customer_events(self.customer["id"]))
        build_customer_timeline(self.customer["id"])
        self.assertEqual(len(ops.get_customer_events(self.customer["id"])), before)

    def test_timeline_excludes_other_customers(self):
        other = ops.add_customer("Other", "9100000002")
        oc = ops.create_conversation(other["id"])
        ops.save_message("Price of granite?", customer_id=other["id"], conversation_id=oc["id"])
        items = build_customer_timeline(self.customer["id"])
        self.assertNotIn(oc["id"], {i["conversation_id"] for i in items})

    def test_unknown_customer(self):
        with self.assertRaises(CustomerNotFoundError):
            build_customer_timeline(9999)


class EndpointTests(ApiTestBase):

    def test_health(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "database": "ok"})

    def test_customers(self):
        r = self.client.get("/customers")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["name"], "Sharma Builders")
        self.assertEqual(r.json()[0]["conversation_count"], 1)

        r = self.client.get(f"/customers/{self.customer['id']}")
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(r.json()["last_activity_at"])

    def test_conversations_and_messages(self):
        r = self.client.get("/conversations", params={"customer_id": self.customer["id"]})
        self.assertEqual([c["id"] for c in r.json()], [self.conv["id"]])
        self.assertEqual(r.json()[0]["message_count"], 3)

        r = self.client.get(f"/customers/{self.customer['id']}/conversations")
        self.assertEqual(len(r.json()), 1)

        r = self.client.get(f"/conversations/{self.conv['id']}/messages")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m["id"] for m in r.json()],
                         [self.m1["id"], self.m2["id"], self.m3["id"]])

    def test_process_then_read_intelligence(self):
        r = self.process(message_ids=[self.m3["id"]])
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["components"]["events"]["events_created"], 2)

        r = self.client.get(f"/conversations/{self.conv['id']}/summary")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["last_message_id"], self.m3["id"])

        r = self.client.get(f"/customers/{self.customer['id']}/events")
        self.assertEqual({e["event_type"] for e in r.json()},
                         {"product_enquiry", "order_confirmation"})
        r = self.client.get(f"/customers/{self.customer['id']}/events",
                            params={"event_type": "order_confirmation"})
        self.assertEqual(len(r.json()), 1)
        self.assertEqual(r.json()[0]["source_message_id"], self.m3["id"])

        r = self.client.get(f"/conversations/{self.conv['id']}/events")
        self.assertEqual(len(r.json()), 2)

        r = self.client.get(f"/customers/{self.customer['id']}/memories")
        self.assertEqual(len(r.json()), 2)
        r = self.client.get(f"/customers/{self.customer['id']}/memories",
                            params={"include_history": True})
        self.assertTrue(all("status" in m for m in r.json()))

        r = self.client.get(f"/customers/{self.customer['id']}/timeline")
        self.assertEqual(r.status_code, 200)
        self.assertIn("business_event", {i["item_type"] for i in r.json()})

        # Second trigger is a no-op.
        r = self.process()
        self.assertEqual(r.json()["status"], "up_to_date")

    def test_recent_events_and_conversation_activity(self):
        self.process()
        r = self.client.get("/events", params={"limit": 1})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()), 1)
        self.assertEqual(r.json()[0]["event_type"], "order_confirmation")  # newest first
        self.assertEqual(self.client.get("/events", params={"event_type": "x"}).status_code, 422)

        conv = self.client.get(f"/conversations/{self.conv['id']}").json()
        self.assertIsNotNone(conv["last_message_at"])

    def test_cors_allows_dashboard_origin(self):
        r = self.client.get("/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_partial_failure_reported(self):
        self.ai.fail = {"events"}
        logging.disable(logging.CRITICAL)
        try:
            r = self.process()
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "partial")
        self.assertEqual(r.json()["components"]["events"]["error"], "RuntimeError")
        self.assertNotIn("boom", r.text)  # internal error text not exposed

    def test_not_found_and_validation_errors(self):
        for path in ("/customers/9999", "/customers/9999/timeline",
                     "/customers/9999/events", "/customers/9999/memories",
                     "/customers/9999/conversations", "/conversations/9999",
                     "/conversations/9999/messages", "/conversations/9999/summary",
                     "/conversations/9999/events"):
            self.assertEqual(self.client.get(path).status_code, 404, path)

        self.assertEqual(self.client.post("/conversations/9999/process").status_code, 404)

        # Summary not generated yet
        self.assertEqual(
            self.client.get(f"/conversations/{self.conv['id']}/summary").status_code, 404
        )

        other_conv = ops.create_conversation(self.customer["id"])
        foreign = ops.save_message("x", conversation_id=other_conv["id"])
        r = self.process(message_ids=[foreign["id"]])
        self.assertEqual(r.status_code, 422)

        r = self.client.get(f"/customers/{self.customer['id']}/events",
                            params={"event_type": "nonsense"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get("/customers/abc").status_code, 422)

    def test_ai_not_configured_returns_503(self):
        from services import intelligence

        app.dependency_overrides[get_ai_components] = lambda: None
        original = intelligence.default_components

        def unconfigured():
            raise intelligence.AIConfigurationError("missing key")

        intelligence.default_components = unconfigured
        try:
            r = self.process()
        finally:
            intelligence.default_components = original
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("key", r.json()["detail"].lower())
        # Messages untouched
        self.assertEqual(len(ops.get_conversation_messages(self.conv["id"])), 3)

    def test_unhandled_error_hides_details(self):
        original = ops.list_customers_with_stats

        def broken(**kwargs):
            raise RuntimeError("secret internal detail")

        ops.list_customers_with_stats = broken
        logging.disable(logging.CRITICAL)
        try:
            r = self.client.get("/customers")
        finally:
            ops.list_customers_with_stats = original
            logging.disable(logging.NOTSET)
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("secret", r.text)


if __name__ == "__main__":
    unittest.main()
