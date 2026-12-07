"""Recommendation engine, approval workflow, tasks, audit and their API.

Temp SQLite only; Gemini is never called.
Run: .venv/bin/python -m unittest test_action_layer -v
"""
import logging
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from temp_db import TempDatabase, install_fake_agent_memory

install_fake_agent_memory()

import database.operations as ops  # noqa: E402
from api.app import app, get_ai_components  # noqa: E402
from database.models import BusinessEvent, Message, Order  # noqa: E402
from services import audit, recommendations as recs, tasks  # noqa: E402
from services.errors import (  # noqa: E402
    ConflictError,
    InvalidReferenceError,
    NotFoundError,
)
from test_intelligence_pipeline import FakeAI  # noqa: E402

TODAY = date(2026, 12, 6)
LATER = datetime.now(timezone.utc) + timedelta(days=5)


class Base(unittest.TestCase):

    def setUp(self):
        self.db = TempDatabase().start()
        self.today_patch = mock.patch.object(tasks, "today", return_value=TODAY)
        self.today_patch.start()
        self.rec_today_patch = mock.patch.object(recs, "today", return_value=TODAY)
        self.rec_today_patch.start()
        self.customer = ops.add_customer("Sharma Builders", "9100000001")
        self.other = ops.add_customer("Other Co", "9100000002")
        self.conv = ops.create_conversation(self.customer["id"])

    def tearDown(self):
        self.today_patch.stop()
        self.rec_today_patch.stop()
        self.db.stop()

    def say(self, content, direction="inbound", conv=None):
        conv = conv or self.conv
        return ops.save_message(content, customer_id=conv["customer_id"],
                                conversation_id=conv["id"], direction=direction)

    def event(self, msg, event_type, title="t", conv=None, **details):
        conv = conv or self.conv
        return ops.save_business_event(conv["customer_id"], conv["id"], msg["id"],
                                       event_type, title, details, 0.9)

    def generate(self, **kw):
        return recs.generate_recommendations(**kw)

    def only(self, result):
        self.assertEqual(len(result["created"]), 1, result)
        return result["created"][0]


class RecommendationRuleTests(Base):

    def test_unanswered_enquiry(self):
        m = self.say("Do you have 300 sqft of Volakas White?")
        ev = self.event(m, "product_enquiry", product="Volakas White", quantity=300,
                        unit="sqft", evidence="300 sqft of Volakas White")
        rec = self.only(self.generate())

        self.assertEqual(rec["recommendation_type"], "respond_to_enquiry")
        self.assertEqual(rec["priority"], "high")
        self.assertEqual(rec["status"], "pending")
        self.assertEqual(rec["customer_id"], self.customer["id"])
        self.assertEqual(rec["conversation_id"], self.conv["id"])
        self.assertEqual(rec["business_event_id"], ev["id"])
        self.assertEqual(rec["source_message_id"], m["id"])
        facts = {f["label"]: f["value"] for f in rec["evidence"]["facts"]}
        self.assertEqual(facts["Product"], "Volakas White")
        self.assertEqual(facts["Quantity"], "300 sqft")
        self.assertEqual(rec["evidence"]["source_quote"], "300 sqft of Volakas White")
        self.assertIn("Volakas White", rec["evidence"]["source_message_excerpt"])
        self.assertIn("No reply", rec["evidence"]["inference"])
        self.assertIsNotNone(rec["created_at"])

    def test_answered_enquiry_waits_then_follows_up_without_assuming_order(self):
        m = self.say("Price of Statuario?")
        self.say("It is 450 per sqft.", direction="outbound")
        self.event(m, "product_enquiry", product="Statuario")

        self.assertEqual(self.generate()["created"], [])  # recent and answered
        rec = self.only(self.generate(now=LATER))
        self.assertEqual(rec["recommendation_type"], "follow_up_enquiry")
        self.assertEqual(rec["priority"], "medium")
        self.assertIn("not an order", rec["evidence"]["inference"])

    def test_enquiry_superseded_by_order_confirmation(self):
        m1 = self.say("Price of Statuario?")
        self.event(m1, "product_enquiry", product="Statuario")
        m2 = self.say("I confirm the order for 200 sqft of Statuario.")
        self.event(m2, "order_confirmation", product="Statuario", quantity=200)

        rec = self.only(self.generate())
        self.assertEqual(rec["recommendation_type"], "review_order_confirmation")
        self.assertIn("No order is created automatically", rec["description"])

    def test_unanswered_quotation_request(self):
        m = self.say("Send a quote for Statuario")
        self.event(m, "quotation_request", product="Statuario")
        self.assertEqual(self.only(self.generate())["recommendation_type"], "send_quotation")

    def test_payment_commitment_is_not_payment_received(self):
        m = self.say("I will pay the advance tomorrow.")
        self.event(m, "payment_commitment", date="tomorrow")
        rec = self.only(self.generate())
        self.assertEqual(rec["recommendation_type"], "check_payment_commitment")
        self.assertIn("No payment has been recorded as received", rec["evidence"]["inference"])
        self.assertNotIn("amount", str(rec["evidence"]["facts"]).lower())

    def test_payment_commitment_suppressed_after_reported_payment(self):
        m1 = self.say("I will pay tomorrow.")
        self.event(m1, "payment_commitment")
        m2 = self.say("I have paid 5000 today.")
        self.event(m2, "payment_received", amount=5000)
        rec = self.only(self.generate())
        self.assertEqual(rec["recommendation_type"], "verify_payment")
        self.assertIn("Verify", rec["description"])

    def test_complaint_and_other(self):
        m1 = self.say("Tiles arrived broken!")
        self.event(m1, "customer_complaint")
        m2 = self.say("Nice weather.")
        self.event(m2, "other")
        rec = self.only(self.generate())
        self.assertEqual(rec["recommendation_type"], "resolve_complaint")
        self.assertEqual(rec["priority"], "high")

    def test_resolved_event_ignored(self):
        m = self.say("Tiles arrived broken!")
        ev = self.event(m, "customer_complaint")
        with ops.SessionLocal() as s:
            s.get(BusinessEvent, ev["id"]).status = "resolved"
            s.commit()
        self.assertEqual(self.generate()["created"], [])

    def test_customer_filter(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        self.assertEqual(self.generate(customer_id=self.other["id"])["created"], [])
        self.assertEqual(len(self.generate(customer_id=self.customer["id"])["created"]), 1)


class RecommendationDuplicateTests(Base):

    def test_generation_is_idempotent(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        self.assertEqual(len(self.generate()["created"]), 1)
        self.assertEqual(self.generate()["created"], [])
        self.assertEqual(len(recs.list_recommendations()), 1)

    def test_same_issue_not_duplicated(self):
        m1 = self.say("Do you have Statuario?")
        self.event(m1, "product_enquiry", product="Statuario")
        m2 = self.say("Is Statuario available?")
        self.event(m2, "product_enquiry", product="statuario ")
        result = self.generate()
        self.assertEqual(len(result["created"]), 1)
        self.assertEqual(result["skipped_duplicates"], 1)

    def test_decided_recommendations_not_recreated(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        rec = self.only(self.generate())
        recs.reject(rec["id"], reason="Already handled by phone")
        self.assertEqual(self.generate()["created"], [])


class CommitmentMemoryTests(Base):

    def test_commitment_memory_creates_recommendation(self):
        m = self.say("I will confirm the order tomorrow.")
        ops.save_customer_memory(self.customer["id"], "commitment",
                                 "Customer will confirm the order tomorrow.",
                                 source_message_id=m["id"], conversation_id=self.conv["id"])
        ops.save_customer_memory(self.customer["id"], "preference", "Prefers Statuario.")
        rec = self.only(self.generate())
        self.assertEqual(rec["recommendation_type"], "follow_up_commitment")
        self.assertIsNotNone(rec["memory_id"])
        self.assertEqual(rec["source_message_id"], m["id"])
        self.assertEqual(rec["conversation_id"], self.conv["id"])

    def test_commitment_suppressed_by_later_order(self):
        m = self.say("I will confirm the order tomorrow.")
        ops.save_customer_memory(self.customer["id"], "commitment", "Will confirm tomorrow.",
                                 source_message_id=m["id"])
        m2 = self.say("Confirmed: 200 sqft Statuario.")
        self.event(m2, "order_confirmation", product="Statuario")
        types = [r["recommendation_type"] for r in self.generate()["created"]]
        self.assertEqual(types, ["review_order_confirmation"])


class ApprovalWorkflowTests(Base):

    def setUp(self):
        super().setUp()
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        self.rec = self.only(self.generate())

    def test_approve_creates_linked_task_and_audit(self):
        due = TODAY + timedelta(days=2)
        result = recs.approve(self.rec["id"], notes="Call today", due_date=due)

        self.assertEqual(result["status"], "approved")
        self.assertEqual(result["decided_by"], "owner")
        self.assertIsNotNone(result["decided_at"])
        self.assertEqual(result["decision_notes"], "Call today")
        self.assertTrue(result["task_created"])
        task = result["task"]
        self.assertEqual(task["recommendation_id"], self.rec["id"])
        self.assertEqual(task["customer_id"], self.customer["id"])
        self.assertEqual(task["conversation_id"], self.conv["id"])
        self.assertEqual(task["priority"], "high")
        self.assertEqual(task["due_date"], due)
        self.assertEqual(task["status"], "open")

        actions = [a["action"] for a in audit.list_audit()]
        self.assertIn("recommendation.approved", actions)
        self.assertIn("task.created", actions)

    def test_repeat_approval_does_not_duplicate_task(self):
        first = recs.approve(self.rec["id"])
        second = recs.approve(self.rec["id"])
        self.assertFalse(second["task_created"])
        self.assertEqual(first["task"]["id"], second["task"]["id"])
        self.assertEqual(len(tasks.list_tasks()), 1)
        approvals = [a for a in audit.list_audit() if a["action"] == "recommendation.approved"]
        self.assertEqual(len(approvals), 1)

    def test_approve_without_task_then_with_task(self):
        result = recs.approve(self.rec["id"], create_task=False)
        self.assertIsNone(result["task_id"])
        result = recs.approve(self.rec["id"], create_task=True)
        self.assertTrue(result["task_created"])

    def test_reject_then_approve_is_blocked(self):
        result = recs.reject(self.rec["id"], reason="Not relevant")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["decision_notes"], "Not relevant")
        with self.assertRaises(ConflictError):
            recs.approve(self.rec["id"])
        self.assertEqual(recs.reject(self.rec["id"])["status"], "rejected")  # idempotent
        self.assertEqual(tasks.list_tasks(), [])
        self.assertIn("recommendation.rejected", [a["action"] for a in audit.list_audit()])

    def test_approved_cannot_be_rejected_or_deferred(self):
        recs.approve(self.rec["id"])
        with self.assertRaises(ConflictError):
            recs.reject(self.rec["id"])
        with self.assertRaises(ConflictError):
            recs.defer(self.rec["id"])

    def test_defer_then_approve(self):
        until = TODAY + timedelta(days=7)
        result = recs.defer(self.rec["id"], notes="Next week", deferred_until=until)
        self.assertEqual(result["status"], "deferred")
        self.assertEqual(result["deferred_until"], until)
        self.assertIn("recommendation.deferred", [a["action"] for a in audit.list_audit()])
        approved = recs.approve(self.rec["id"])
        self.assertEqual(approved["status"], "approved")
        self.assertIsNone(approved["deferred_until"])

    def test_defer_requires_future_date(self):
        with self.assertRaises(InvalidReferenceError):
            recs.defer(self.rec["id"], deferred_until=TODAY)

    def test_unknown_recommendation(self):
        for action in (recs.approve, recs.reject, recs.defer, recs.get_recommendation):
            with self.assertRaises(NotFoundError):
                action(9999)

    def test_approval_never_touches_business_records(self):
        def counts():
            with ops.SessionLocal() as s:
                return (
                    s.scalar(select(func.count(Message.id))),
                    s.scalar(select(func.count(Order.id))),
                    s.scalar(select(func.count(BusinessEvent.id))),
                    [e.status for e in s.scalars(select(BusinessEvent)).all()],
                )
        before = counts()
        recs.approve(self.rec["id"])
        self.assertEqual(counts(), before)

    def test_completing_task_resolves_event_so_no_new_recommendation(self):
        task = recs.approve(self.rec["id"])["task"]
        tasks.complete_task(task["id"], notes="Replaced tiles")
        with ops.SessionLocal() as s:
            self.assertEqual(s.get(BusinessEvent, self.rec["business_event_id"]).status, "resolved")
        self.assertEqual(self.generate()["created"], [])


class TaskTests(Base):

    def make(self, **kw):
        fields = dict(title="Call about samples", customer_id=self.customer["id"])
        fields.update(kw)
        return tasks.create_task(**fields)

    def test_manual_task(self):
        task = self.make(conversation_id=self.conv["id"], due_date=TODAY, priority="high",
                         description="  bring samples ")
        self.assertEqual(task["status"], "open")
        self.assertEqual(task["description"], "bring samples")
        self.assertIsNone(task["recommendation_id"])
        self.assertFalse(task["is_overdue"])
        self.assertEqual(audit.list_audit("task", task["id"])[0]["action"], "task.created")

    def test_invalid_references(self):
        other_conv = ops.create_conversation(self.other["id"])
        cases = [
            dict(customer_id=9999),
            dict(conversation_id=9999),
            dict(conversation_id=other_conv["id"]),
            dict(title="   "),
            dict(priority="urgent"),
            dict(recommendation_id=9999),
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(InvalidReferenceError):
                self.make(**case)
        self.assertEqual(tasks.list_tasks(), [])

    def test_lifecycle_complete(self):
        task = self.make()
        self.assertEqual(tasks.start_task(task["id"])["status"], "in_progress")
        done = tasks.complete_task(task["id"], notes="done")
        self.assertEqual(done["status"], "completed")
        self.assertIsNotNone(done["completed_at"])
        self.assertEqual(tasks.complete_task(task["id"])["status"], "completed")  # idempotent
        with self.assertRaises(ConflictError):
            tasks.cancel_task(task["id"])
        with self.assertRaises(ConflictError):
            tasks.update_task(task["id"], {"title": "x"})
        with self.assertRaises(ConflictError):
            tasks.start_task(task["id"])
        actions = [a["action"] for a in audit.list_audit("task", task["id"])]
        self.assertEqual(actions, ["task.completed", "task.updated", "task.created"])

    def test_lifecycle_cancel(self):
        task = self.make()
        self.assertEqual(tasks.cancel_task(task["id"], reason="dup")["status"], "cancelled")
        with self.assertRaises(ConflictError):
            tasks.complete_task(task["id"])
        self.assertEqual(audit.list_audit("task", task["id"])[0]["details"]["reason"], "dup")

    def test_update_records_diff(self):
        task = self.make()
        new_due = TODAY + timedelta(days=3)
        updated = tasks.update_task(task["id"], {"due_date": new_due, "priority": "low"})
        self.assertEqual(updated["due_date"], new_due)
        entry = audit.list_audit("task", task["id"])[0]
        self.assertEqual(entry["action"], "task.updated")
        self.assertEqual(set(entry["details"]["changes"]), {"due_date", "priority"})

        before = len(audit.list_audit())
        tasks.update_task(task["id"], {"priority": "low"})  # no change -> no audit
        self.assertEqual(len(audit.list_audit()), before)

        cleared = tasks.update_task(task["id"], {"due_date": None})
        self.assertIsNone(cleared["due_date"])
        with self.assertRaises(InvalidReferenceError):
            tasks.update_task(task["id"], {"status": "completed"})

    def test_overdue_and_filters(self):
        late = self.make(title="late", due_date=TODAY - timedelta(days=1), priority="high")
        self.make(title="future", due_date=TODAY + timedelta(days=1))
        self.make(title="undated", priority="low")
        done = self.make(title="done late", due_date=TODAY - timedelta(days=4))
        tasks.complete_task(done["id"])

        overdue = tasks.list_tasks(overdue=True)
        self.assertEqual([t["id"] for t in overdue], [late["id"]])
        self.assertTrue(overdue[0]["is_overdue"])
        self.assertFalse(tasks.get_task(done["id"])["is_overdue"])

        self.assertEqual([t["title"] for t in tasks.list_tasks(status="open")],
                         ["late", "future", "undated"])  # dated first, by due date
        self.assertEqual(len(tasks.list_tasks(priority="low")), 1)
        self.assertEqual(tasks.task_counts(), {"open_tasks": 3, "overdue_tasks": 1, "due_today_tasks": 0})
        with self.assertRaises(InvalidReferenceError):
            tasks.list_tasks(status="nope")

    def test_second_task_for_same_recommendation_rejected(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        rec = self.only(self.generate())
        recs.approve(rec["id"])
        with self.assertRaises(ConflictError):
            self.make(recommendation_id=rec["id"])

    def test_unknown_task(self):
        for action in (tasks.get_task, tasks.start_task, tasks.complete_task, tasks.cancel_task):
            with self.assertRaises(NotFoundError):
                action(9999)


class ActionApiTests(Base):

    def setUp(self):
        super().setUp()
        self.ai = FakeAI()
        app.dependency_overrides[get_ai_components] = self.ai.components
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()
        super().tearDown()

    def test_end_to_end_owner_flow(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint", title="Broken tiles")

        r = self.client.post("/recommendations/generate", json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["created"]), 1)

        r = self.client.get("/recommendations", params={"status": "pending"})
        rec = r.json()[0]
        self.assertEqual(rec["evidence"]["facts"][0]["value"], "Broken tiles")

        r = self.client.post(f"/recommendations/{rec['id']}/approve",
                             json={"due_date": "2026-12-08", "notes": "call"})
        self.assertEqual(r.status_code, 200, r.text)
        task_id = r.json()["task"]["id"]
        self.assertEqual(self.client.get(f"/recommendations/{rec['id']}").json()["task_id"], task_id)

        self.assertEqual(self.client.get("/workflow/summary").json(), {
            "pending_recommendations": 0, "deferred_recommendations": 0,
            "open_tasks": 1, "overdue_tasks": 0, "due_today_tasks": 0,
        })

        r = self.client.patch(f"/tasks/{task_id}", json={"due_date": "2026-12-01"})
        self.assertTrue(r.json()["is_overdue"])
        self.assertEqual(len(self.client.get("/tasks", params={"overdue": True}).json()), 1)

        self.assertEqual(self.client.post(f"/tasks/{task_id}/start").json()["status"], "in_progress")
        r = self.client.post(f"/tasks/{task_id}/complete", json={"notes": "replaced"})
        self.assertEqual(r.json()["status"], "completed")

        actions = [a["action"] for a in self.client.get("/audit").json()]
        self.assertEqual(actions, ["task.completed", "task.updated", "task.updated",
                                   "task.created", "recommendation.approved"])
        self.assertEqual(len(self.client.get("/audit", params={"entity_type": "task",
                                                               "entity_id": task_id}).json()), 4)

    def test_manual_task_api(self):
        r = self.client.post("/tasks", json={"title": "Send samples",
                                             "customer_id": self.customer["id"],
                                             "conversation_id": self.conv["id"],
                                             "priority": "low"})
        self.assertEqual(r.status_code, 201, r.text)
        task_id = r.json()["id"]
        self.assertEqual(self.client.get(f"/tasks/{task_id}").status_code, 200)
        r = self.client.patch(f"/tasks/{task_id}", json={"title": "Send 3 samples"})
        self.assertEqual(r.json()["title"], "Send 3 samples")
        self.assertEqual(self.client.post(f"/tasks/{task_id}/cancel", json={"notes": "dup"}).json()["status"], "cancelled")

    def test_error_codes(self):
        m = self.say("Tiles arrived broken!")
        self.event(m, "customer_complaint")
        rec_id = self.client.post("/recommendations/generate").json()["created"][0]["id"]

        checks = [
            (self.client.get("/recommendations/9999"), 404),
            (self.client.post("/recommendations/9999/approve"), 404),
            (self.client.get("/tasks/9999"), 404),
            (self.client.patch("/tasks/9999", json={"title": "x"}), 404),
            (self.client.get("/recommendations", params={"status": "bogus"}), 422),
            (self.client.get("/recommendations", params={"recommendation_type": "bogus"}), 422),
            (self.client.get("/tasks", params={"priority": "urgent"}), 422),
            (self.client.get("/audit", params={"entity_type": "customer"}), 422),
            (self.client.post("/recommendations/generate", json={"customer_id": 9999}), 404),
            (self.client.post(f"/recommendations/{rec_id}/defer", json={"deferred_until": "2020-01-01"}), 422),
            (self.client.post(f"/recommendations/{rec_id}/approve", json={"task_priority": "urgent"}), 422),
            (self.client.post("/tasks", json={"title": "x", "customer_id": 9999}), 422),
            (self.client.post("/tasks", json={"title": "", "customer_id": self.customer["id"]}), 422),
            (self.client.post("/tasks", json={"customer_id": self.customer["id"]}), 422),
            (self.client.post("/tasks", json={"title": "x", "customer_id": self.customer["id"],
                                              "due_date": "not-a-date"}), 422),
        ]
        for response, expected in checks:
            with self.subTest(url=str(response.request.url), body=response.text):
                self.assertEqual(response.status_code, expected)

        task = self.client.post("/tasks", json={"title": "x", "customer_id": self.customer["id"]}).json()
        self.assertEqual(self.client.patch(f"/tasks/{task['id']}", json={"title": None}).status_code, 422)
        self.client.post(f"/tasks/{task['id']}/complete")
        self.assertEqual(self.client.post(f"/tasks/{task['id']}/cancel").status_code, 409)

        self.assertEqual(self.client.post(f"/recommendations/{rec_id}/reject").status_code, 200)
        r = self.client.post(f"/recommendations/{rec_id}/approve")
        self.assertEqual(r.status_code, 409)
        self.assertIn("rejected", r.json()["detail"])

    def test_process_endpoint_generates_recommendations(self):
        self.say("Do you have 300 sqft of Volakas White?")
        r = self.client.post(f"/conversations/{self.conv['id']}/process")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["recommendations_created"], 1)
        self.assertEqual(self.client.get("/recommendations").json()[0]["recommendation_type"],
                         "respond_to_enquiry")
        # Re-processing creates nothing new.
        r = self.client.post(f"/conversations/{self.conv['id']}/process")
        self.assertEqual(r.json()["recommendations_created"], 0)

    def test_recommendation_failure_does_not_break_processing(self):
        self.say("Do you have 300 sqft of Volakas White?")
        logging.disable(logging.CRITICAL)
        try:
            with mock.patch.object(recs, "generate_recommendations", side_effect=RuntimeError("x")):
                r = self.client.post(f"/conversations/{self.conv['id']}/process")
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "completed")
        self.assertIsNone(r.json()["recommendations_created"])

    def test_server_errors_keep_cors_headers(self):
        logging.disable(logging.CRITICAL)
        try:
            with mock.patch.object(tasks, "task_counts", side_effect=RuntimeError("secret")):
                r = self.client.get("/workflow/summary", headers={"Origin": "http://localhost:5173"})
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(r.status_code, 500)
        self.assertEqual(r.json(), {"detail": "Internal server error."})
        self.assertEqual(r.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_health_reports_missing_migration(self):
        with mock.patch.object(ops, "missing_tables", return_value=["recommendations"]):
            r = self.client.get("/health")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["database"], "migration_required")
        self.assertEqual(self.client.get("/health").json(), {"status": "ok", "database": "ok"})

    def test_cors_allows_patch(self):
        r = self.client.options("/tasks/1", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
        })
        self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
