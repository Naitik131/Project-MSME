"""Enquiry agent -> action engine workflow tests.

Temp SQLite + mock connector only. No Gemini, no network.
Run from the project root:
    GOOGLE_API_KEY= PYTHONPATH=.:TESTS .venv/bin/python -m unittest test_enquiry_agent -v
"""
import json
import logging
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from temp_db import TempDatabase, install_fake_agent_memory

install_fake_agent_memory()

import database.operations as ops  # noqa: E402
from actions import policy, service as actions  # noqa: E402
from agent import action_agent  # noqa: E402
from agent.action_agent import parse_enquiry  # noqa: E402
from api.app import app  # noqa: E402
from database.models import BusinessEvent, Message, Recommendation  # noqa: E402
from integrations import manager  # noqa: E402
from integrations.connectors.mock import connector as mock_connector  # noqa: E402
from integrations.connectors.mock import inject_failures, reset_mock_state  # noqa: E402
from services import audit  # noqa: E402
from services.command_centre import command_centre  # noqa: E402
from services.errors import ConflictError, InvalidReferenceError, PermissionDeniedError  # noqa: E402

WS = 1
ENQUIRY = "Do you have 500 sqft of Volakas White available?"


class ParserTests(unittest.TestCase):

    def test_parse(self):
        cases = {
            ENQUIRY: (True, "Volakas White", 500.0, "sqft"),
            "Is 1,200 sq ft Black Galaxy available today?": (True, "Black Galaxy", 1200.0, "sqft"),
            "do you have statuario in stock": (True, "statuario", None, None),
            "Do you still have it?": (True, None, None, None),
            "Thanks, see you tomorrow": (False, None, None, None),
        }
        for text, (is_enquiry, product, qty, unit) in cases.items():
            p = parse_enquiry(text)
            self.assertEqual((p["is_enquiry"], p["product"], p["quantity"], p["unit"]),
                             (is_enquiry, product, qty, unit), text)


class Base(unittest.TestCase):

    def setUp(self):
        self.db = TempDatabase().start()
        reset_mock_state()
        logging.disable(logging.CRITICAL)
        self.customer = ops.add_customer("Ravi Kumar", "9000000001")
        self.conv = ops.create_conversation(customer_id=self.customer["id"])["id"]

    def tearDown(self):
        logging.disable(logging.NOTSET)
        self.db.stop()

    def connect(self, permissions=("read", "write")):
        manager.connect(WS, "mock", permissions=list(permissions))

    def say(self, text, direction="inbound"):
        return ops.save_message(text, customer_id=self.customer["id"],
                                conversation_id=self.conv, direction=direction)["id"]

    def run_agent(self, text):
        self.say(text)
        out = action_agent.run_for_conversation(self.conv, WS)
        self.assertEqual(out["errors"], [])
        self.assertEqual(len(out["results"]), 1)
        return out["results"][0]

    def outbound(self):
        with ops.SessionLocal() as s:
            return s.scalars(select(Message.content).where(
                Message.conversation_id == self.conv, Message.direction == "outbound")).all()

    def alerts(self):
        with ops.SessionLocal() as s:
            return s.scalars(select(Recommendation).where(
                Recommendation.recommendation_type == "check_inventory")).all()


class ApprovalWorkflowTests(Base):

    def test_full_enquiry_with_owner_approval(self):
        self.connect()
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["outcome"], "available")
        self.assertEqual((r["product"], r["quantity"]), ("Volakas White", 500.0))
        self.assertEqual([s.split(":")[0] for s in r["steps"]],
                         ["detect", "context", "lookup", "interpret", "respond", "record"])

        lookup = actions.get_action(WS, r["lookup_action_id"])
        self.assertEqual((lookup["status"], lookup["policy_mode"], lookup["autonomous"]),
                         ("completed", "autonomous", True))
        self.assertEqual(lookup["result"]["data"]["available_sqft"], 650.0)

        reply = actions.get_action(WS, r["reply_action_id"])
        self.assertEqual(reply["status"], "awaiting_approval")
        self.assertEqual(reply["policy_mode"], "approval_required")
        self.assertEqual((reply["customer_id"], reply["conversation_id"]), (self.customer["id"], self.conv))
        body = reply["input"]["body"]
        self.assertIn("Hi Ravi", body)
        self.assertIn("650 sqft of Volakas White", body)
        self.assertIn("500 sqft", body)
        for word in ("price", "₹", "rs", "order", "reserve"):
            self.assertNotIn(word, body.lower().split())
        self.assertEqual(self.outbound(), [])  # nothing sent before approval
        self.assertEqual(mock_connector._state(WS)["write_calls"], 0)

        with self.assertRaises(ConflictError):
            actions.execute(WS, reply["id"])
        actions.approve(WS, reply["id"])
        done = actions.execute(WS, reply["id"])
        self.assertEqual(done["status"], "completed")
        self.assertFalse(done["autonomous"])
        self.assertEqual(self.outbound(), [body])  # conversation history updated
        record = mock_connector._state(WS)["records"][done["result"]["external_id"]]
        self.assertEqual(record["payload"]["to"], f"conversation:{self.conv}")

        # Retries / re-runs never duplicate messages or actions.
        actions.execute(WS, reply["id"])
        again = action_agent.handle_message(self.conv, r["message_id"], WS)
        self.assertEqual((again["lookup_action_id"], again["reply_action_id"]),
                         (r["lookup_action_id"], r["reply_action_id"]))
        self.assertEqual(action_agent.run_for_conversation(self.conv, WS)["results"], [])
        self.assertEqual(len(self.outbound()), 1)
        self.assertEqual(len(mock_connector._state(WS)["records"]), 1)
        self.assertEqual(len(actions.list_actions(WS)), 2)

        trail = [a["action"] for a in audit.list_audit(limit=100)]
        for expected in ("agent.enquiry_handled", "action.proposed", "action.approved", "action.completed"):
            self.assertIn(expected, trail)
        agent_entries = audit.list_audit(entity_type="conversation", entity_id=self.conv)
        self.assertEqual(agent_entries[0]["details"]["outcome"], "available")


class AutonomousWorkflowTests(Base):

    def test_autonomous_reply_when_owner_opts_in(self):
        self.connect()
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["reply_status"], "completed")
        reply = actions.get_action(WS, r["reply_action_id"])
        self.assertTrue(reply["autonomous"])
        self.assertEqual(len(self.outbound()), 1)
        centre = command_centre(WS)
        self.assertEqual({a["id"] for a in centre["recent_autonomous"]},
                         {r["lookup_action_id"], r["reply_action_id"]})
        self.assertEqual(centre["awaiting_approval"], [])

    def test_retry_after_failed_send_has_no_duplicate(self):
        self.connect()
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        inject_failures(WS, writes=1)
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["reply_status"], "failed")
        self.assertEqual(self.outbound(), [])
        self.assertEqual([a["id"] for a in command_centre(WS)["failed"]], [r["reply_action_id"]])

        self.assertEqual(actions.execute(WS, r["reply_action_id"])["status"], "completed")
        inject_failures(WS, unverified=0)
        action_agent.handle_message(self.conv, r["message_id"], WS)
        self.assertEqual(len(self.outbound()), 1)
        self.assertEqual(len(mock_connector._state(WS)["records"]), 1)

    def test_unverified_send_is_failed_then_retry_once(self):
        self.connect()
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        inject_failures(WS, unverified=1)
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["reply_status"], "failed")  # sent but unconfirmed: not success
        self.assertEqual(self.outbound(), [])
        actions.execute(WS, r["reply_action_id"])
        self.assertEqual(len(self.outbound()), 1)
        self.assertEqual(len(mock_connector._state(WS)["records"]), 1)


class OutcomeTests(Base):

    def setUp(self):
        super().setUp()
        self.connect()

    def reply_body(self, r):
        return actions.get_action(WS, r["reply_action_id"])["input"]["body"]

    def test_insufficient_stock(self):
        r = self.run_agent("Do you have 900 sqft of Statuario?")
        self.assertEqual(r["outcome"], "insufficient")
        self.assertIn("200 sqft of Statuario", self.reply_body(r))
        self.assertIn("less than the 900 sqft", self.reply_body(r))

    def test_out_of_stock(self):
        r = self.run_agent("Do you have Black Galaxy in stock?")
        self.assertEqual(r["outcome"], "out_of_stock")
        self.assertIn("out of stock", self.reply_body(r))

    def test_quantity_unspecified(self):
        r = self.run_agent("Do you have Volakas White in stock?")
        self.assertEqual(r["outcome"], "available_quantity_unspecified")
        self.assertIn("How much do you need?", self.reply_body(r))

    def test_unknown_product(self):
        r = self.run_agent("Do you have 100 sqft of Pink Onyx?")
        self.assertEqual(r["outcome"], "not_found")
        self.assertIn('"Pink Onyx"', self.reply_body(r))
        self.assertNotIn("sqft of Pink Onyx in stock", self.reply_body(r))

    def test_missing_product(self):
        r = self.run_agent("Do you have it available?")
        self.assertEqual(r["outcome"], "missing_product")
        self.assertIsNone(r["lookup_action_id"])
        self.assertIn("which product", self.reply_body(r))

    def test_product_from_customer_context(self):
        first = self.say("Interested in Statuario")
        with ops.SessionLocal() as s:
            s.add(BusinessEvent(customer_id=self.customer["id"], conversation_id=self.conv,
                                source_message_id=first, event_type="product_enquiry",
                                title="Statuario", details=json.dumps({"product": "Statuario"})))
            s.commit()
        ops.set_processing_state(self.conv, action_agent.COMPONENT, "completed", last_message_id=first)
        r = self.run_agent("Do you still have it?")
        self.assertEqual(r["product"], "Statuario")
        self.assertEqual(r["outcome"], "available_quantity_unspecified")

    def test_business_event_facts_take_precedence(self):
        msg = self.say("Need some of that white marble, about 300 square feet, is it available?")
        with ops.SessionLocal() as s:
            s.add(BusinessEvent(customer_id=self.customer["id"], conversation_id=self.conv,
                                source_message_id=msg, event_type="product_enquiry", title="x",
                                details=json.dumps({"product": "Volakas White", "quantity": 300, "unit": "sqft"})))
            s.commit()
        r = action_agent.handle_message(self.conv, msg, WS)
        self.assertEqual((r["product"], r["quantity"], r["outcome"]), ("Volakas White", 300.0, "available"))

    def test_uncertain_inventory_alerts_owner_without_reply(self):
        r = self.run_agent("Do you have 500 sqft of Carrara White?")
        self.assertEqual(r["outcome"], "uncertain")
        self.assertIsNone(r["reply_action_id"])
        [alert] = self.alerts()
        self.assertEqual((alert.priority, alert.status), ("high", "pending"))
        self.assertIn("not verified", alert.description)
        self.assertTrue(any(a["kind"] == "recommendation" for a in command_centre(WS)["alerts"]))
        action_agent.handle_message(self.conv, r["message_id"], WS)
        self.assertEqual(len(self.alerts()), 1)  # no duplicate alerts

    def test_tool_failure_then_retry(self):
        inject_failures(WS, reads=1)
        r = self.run_agent(ENQUIRY)
        self.assertEqual((r["outcome"], r["lookup_status"]), ("tool_failed", "failed"))
        self.assertIsNone(r["reply_action_id"])
        self.assertEqual(len(self.alerts()), 1)
        self.assertEqual([a["id"] for a in command_centre(WS)["failed"]], [r["lookup_action_id"]])

        retry = action_agent.handle_message(self.conv, r["message_id"], WS)
        self.assertEqual((retry["outcome"], retry["lookup_action_id"]), ("available", r["lookup_action_id"]))
        self.assertEqual(actions.get_action(WS, r["lookup_action_id"])["attempts"], 2)
        self.assertEqual(retry["reply_status"], "awaiting_approval")

    def test_non_enquiry_does_nothing(self):
        r = self.run_agent("Thanks, talk tomorrow")
        self.assertEqual(r["outcome"], "not_enquiry")
        self.assertEqual(actions.list_actions(WS), [])

    def test_first_run_ignores_answered_history(self):
        self.say(ENQUIRY)
        self.say("Yes we have it", direction="outbound")
        self.assertEqual(action_agent.run_for_conversation(self.conv, WS)["results"], [])
        self.assertEqual(actions.list_actions(WS), [])


class PermissionAndPolicyTests(Base):

    def test_not_connected_does_nothing(self):
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["outcome"], "tool_unavailable")
        self.assertEqual(actions.list_actions(WS), [])
        self.assertEqual(self.alerts(), [])

    def test_write_permission_denied(self):
        self.connect(["read"])
        r = self.run_agent(ENQUIRY)
        actions.approve(WS, r["reply_action_id"])
        with self.assertRaises(PermissionDeniedError):
            actions.execute(WS, r["reply_action_id"])
        self.assertEqual(actions.get_action(WS, r["reply_action_id"])["status"], "approved")
        self.assertEqual(self.outbound(), [])
        self.assertIn(r["reply_action_id"], [a["id"] for a in command_centre(WS)["ready_to_execute"]])

    def test_autonomous_reply_still_needs_write_permission(self):
        self.connect(["read"])
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["reply_status"], "proposed")
        self.assertEqual(self.outbound(), [])
        self.assertIn("action.blocked", [a["action"] for a in audit.list_audit(entity_type="action")])

    def test_restricted_reply_is_blocked(self):
        self.connect()
        policy.set_policy(WS, "mock.reply_to_customer", "restricted")
        r = self.run_agent(ENQUIRY)
        reply = actions.get_action(WS, r["reply_action_id"])
        self.assertEqual((reply["status"], reply["decided_by"]), ("rejected", "policy"))
        with self.assertRaises(ConflictError):
            actions.execute(WS, reply["id"])
        self.assertEqual(self.outbound(), [])

    def test_restricted_lookup(self):
        self.connect()
        policy.set_policy(WS, "mock.check_inventory", "restricted")
        r = self.run_agent(ENQUIRY)
        self.assertEqual(r["outcome"], "lookup_restricted")
        self.assertIsNone(r["reply_action_id"])
        self.assertEqual(len(self.alerts()), 1)

    def test_policy_tightened_after_proposal(self):
        self.connect()
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        action, _ = actions.propose(WS, "mock.reply_to_customer", {"conversation_id": self.conv, "body": "Hi"},
                                    initiated_by=action_agent.AGENT)
        self.assertEqual(action["status"], "proposed")
        policy.set_policy(WS, "mock.reply_to_customer", "approval_required")
        with self.assertRaises(ConflictError):
            actions.execute(WS, action["id"])
        self.assertEqual(actions.get_action(WS, action["id"])["status"], "awaiting_approval")
        actions.approve(WS, action["id"])
        self.assertEqual(actions.execute(WS, action["id"])["status"], "completed")

    def test_policy_defaults_and_validation(self):
        modes = {p["action_name"]: p["mode"] for p in policy.list_policies(WS)}
        self.assertEqual(modes["mock.check_inventory"], "autonomous")
        for name in ("mock.reply_to_customer", "mock.create_note", "mock.send_message", "mock.list_contacts"):
            self.assertEqual(modes[name], "approval_required", name)
        with self.assertRaises(InvalidReferenceError):
            policy.set_policy(WS, "mock.create_note", "autonomous")
        with self.assertRaises(InvalidReferenceError):
            policy.set_policy(WS, "mock.reply_to_customer", "yolo")
        policy.set_policy(WS, "mock.reply_to_customer", "autonomous")
        self.assertEqual(audit.list_audit(entity_type="action_policy")[0]["action"], "policy.changed")

    def test_owner_actions_unaffected_by_agent_policy(self):
        self.connect()
        policy.set_policy(WS, "mock.list_contacts", "restricted")
        action, _ = actions.propose(WS, "mock.list_contacts")
        self.assertEqual(actions.execute(WS, action["id"])["status"], "completed")


class ApiTests(Base):

    def setUp(self):
        super().setUp()
        self.client = TestClient(app, raise_server_exceptions=False)

    def test_endpoints(self):
        self.client.post("/integrations/mock/connect", json={"permissions": ["read", "write"]})
        self.say(ENQUIRY)
        r = self.client.post(f"/conversations/{self.conv}/agent/run")
        self.assertEqual(r.status_code, 200)
        result = r.json()["results"][0]
        self.assertEqual(result["outcome"], "available")
        self.assertEqual(self.client.post("/conversations/999/agent/run").status_code, 404)

        centre = self.client.get("/command-centre").json()
        self.assertEqual([a["id"] for a in centre["awaiting_approval"]], [result["reply_action_id"]])
        self.assertEqual([a["id"] for a in centre["recent_autonomous"]], [result["lookup_action_id"]])

        reply_id = result["reply_action_id"]
        self.assertEqual(self.client.post(f"/actions/{reply_id}/approve", json={}).json()["status"], "approved")
        centre = self.client.get("/command-centre").json()
        self.assertEqual([a["id"] for a in centre["ready_to_execute"]], [reply_id])
        self.assertEqual(self.client.post(f"/actions/{reply_id}/execute").json()["status"], "completed")
        messages = self.client.get(f"/conversations/{self.conv}/messages").json()
        self.assertEqual(messages[-1]["direction"], "outbound")

        policies = self.client.get("/actions/policies").json()
        self.assertIn("mock.reply_to_customer", [p["action_name"] for p in policies])
        r = self.client.put("/actions/policies/mock.reply_to_customer", json={"mode": "autonomous"})
        self.assertEqual(r.json()["mode"], "autonomous")
        self.assertEqual(self.client.put("/actions/policies/mock.create_note",
                                         json={"mode": "autonomous"}).status_code, 422)
        self.assertEqual(self.client.put("/actions/policies/mock.create_note",
                                         json={"mode": "bogus"}).status_code, 422)
        audit_r = self.client.get("/audit", params={"entity_type": "conversation"})
        self.assertEqual(audit_r.json()[0]["action"], "agent.enquiry_handled")


if __name__ == "__main__":
    unittest.main()
