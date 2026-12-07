"""Pipeline tests with mocked AI. No Gemini calls, temp SQLite only.

Run: .venv/bin/python -m unittest test_intelligence_pipeline -v
"""
import unittest

from temp_db import TempDatabase, install_fake_agent_memory

install_fake_agent_memory()

import database.operations as ops  # noqa: E402
from agent.business_event import (  # noqa: E402
    BusinessEventFact,
    EventDetails,
    apply_extraction_guards,
)
from agent.customer_memory import (  # noqa: E402
    MemoryFact,
    execute_memory_decisions,
)
from services import intelligence  # noqa: E402
from services.intelligence import (  # noqa: E402
    IntelligenceComponents,
    process_conversation,
)


class FakeAI:
    """Deterministic stand-in for the Gemini components."""

    def __init__(self):
        self.calls = {"summary": [], "memory": [], "consolidate": [], "events": []}
        self.fail = set()
        self.memory_decisions = None  # optional override

    def summarize(self, previous, messages):
        self.calls["summary"].append([m["id"] for m in messages])
        if "summary" in self.fail:
            raise RuntimeError("summary boom")
        ids = ",".join(str(m["id"]) for m in messages)
        return f"{previous} | msgs {ids}".strip(" |")

    def extract_memories(self, messages):
        self.calls["memory"].append([m["id"] for m in messages])
        if "memory" in self.fail:
            raise RuntimeError("memory boom")
        return [
            MemoryFact(
                memory_type="interest",
                content=f"Customer interested in {m['content'].split(' of ')[-1].rstrip('.?')}",
                source_message_id=m["id"],
                confidence=0.85,
            )
            for m in messages
            if m["direction"] == "inbound" and " of " in m["content"]
        ]

    def consolidate(self, customer_id, new_memories):
        self.calls["consolidate"].append(len(new_memories))
        if self.memory_decisions is not None:
            return self.memory_decisions
        return [
            {"new_memory_index": i, "action": "add",
             "existing_memory_id": None, "reason": "new"}
            for i in range(len(new_memories))
        ]

    def extract_events(self, messages):
        self.calls["events"].append([m["id"] for m in messages])
        if "events" in self.fail:
            raise RuntimeError("events boom")
        facts = []
        for m in messages:
            text = m["content"].lower()
            if "confirm" in text:
                facts.append(BusinessEventFact(
                    event_type="order_confirmation", title="Order confirmed",
                    source_message_id=m["id"], confidence=0.95,
                    details=EventDetails(product="Statuario", quantity=200,
                                         evidence="confirm the order"),
                ))
            elif "price" in text or "have" in text:
                facts.append(BusinessEventFact(
                    event_type="product_enquiry", title="Enquiry",
                    source_message_id=m["id"], confidence=0.9,
                    details=EventDetails(product="Volakas White", quantity=300),
                ))
            elif "will pay" in text:
                facts.append(BusinessEventFact(
                    event_type="payment_commitment", title="Will pay advance",
                    source_message_id=m["id"], confidence=0.9,
                    details=EventDetails(date="tomorrow"),
                ))
        # Run the real deterministic guards, as the real extractor does.
        return apply_extraction_guards(facts, messages)

    def components(self):
        return IntelligenceComponents(
            summarize=self.summarize,
            extract_memories=self.extract_memories,
            consolidate_memories=self.consolidate,
            apply_memory_decisions=execute_memory_decisions,
            extract_events=self.extract_events,
        )


class PipelineTestBase(unittest.TestCase):

    def setUp(self):
        self.db = TempDatabase().start()
        self.ai = FakeAI()
        self.customer = ops.add_customer("Sharma Builders", "9100000001")
        self.conv = ops.create_conversation(self.customer["id"])

    def tearDown(self):
        self.db.stop()

    def say(self, content, conv=None, direction="inbound"):
        conv = conv or self.conv
        return ops.save_message(
            content, customer_id=conv["customer_id"],
            conversation_id=conv["id"], direction=direction,
        )

    def process(self, conv=None, **kwargs):
        conv = conv or self.conv
        return process_conversation(
            conv["id"], components=self.ai.components(), **kwargs
        )


class EndToEndTests(PipelineTestBase):

    def test_full_pipeline(self):
        m1 = self.say("Do you have 300 sqft of Volakas White?")
        m2 = self.say("Please confirm the order for 200 sqft of Statuario.")
        m3 = self.say("I will pay the advance tomorrow.")

        result = self.process(new_message_ids=[m1["id"], m2["id"], m3["id"]])

        self.assertEqual(result["status"], "completed")
        for name in ("summary", "memory", "events"):
            self.assertEqual(result["components"][name]["status"], "processed")
            self.assertEqual(result["components"][name]["last_message_id"], m3["id"])

        # One batched call per component, not one per message.
        self.assertEqual(self.ai.calls["summary"], [[m1["id"], m2["id"], m3["id"]]])
        self.assertEqual(len(self.ai.calls["events"]), 1)

        summary = ops.get_conversation_summary(self.conv["id"])
        self.assertEqual(summary["last_message_id"], m3["id"])
        self.assertEqual(summary["message_count"], 3)

        memories = ops.get_customer_memories(self.customer["id"])
        self.assertEqual(
            {m["source_message_id"] for m in memories}, {m1["id"], m2["id"]}
        )

        events = {e["event_type"]: e for e in ops.get_conversation_events(self.conv["id"])}
        self.assertEqual(
            set(events), {"product_enquiry", "order_confirmation", "payment_commitment"}
        )
        self.assertEqual(events["product_enquiry"]["source_message_id"], m1["id"])
        self.assertEqual(events["order_confirmation"]["source_message_id"], m2["id"])
        self.assertEqual(events["order_confirmation"]["details"]["evidence"], "confirm the order")
        self.assertEqual(events["payment_commitment"]["source_message_id"], m3["id"])
        self.assertNotIn("payment_received", events)
        self.assertEqual(result["components"]["events"]["events_created"], 3)

        for name in ("summary", "memory", "events"):
            state = ops.get_processing_state(self.conv["id"], name)
            self.assertEqual(state["status"], "success")
            self.assertEqual(state["last_message_id"], m3["id"])

    def test_conversation_without_customer(self):
        conv = ops.create_conversation(customer_id=None)
        self.say("Do you have 300 sqft of Volakas White?", conv=conv)
        result = self.process(conv)
        self.assertEqual(result["components"]["summary"]["status"], "processed")
        self.assertEqual(result["components"]["memory"]["status"], "skipped_no_customer")
        self.assertEqual(result["components"]["events"]["status"], "skipped_no_customer")
        self.assertEqual(self.ai.calls["events"], [])

    def test_trivial_messages_skip_ai_but_advance(self):
        m = self.say("Hi!")
        self.say("Thank you", direction="outbound")
        result = self.process()
        for name in ("summary", "memory", "events"):
            self.assertEqual(result["components"][name]["status"], "skipped_trivial")
        self.assertEqual(self.ai.calls, {"summary": [], "memory": [], "consolidate": [], "events": []})
        self.assertGreater(ops.get_processing_state(self.conv["id"], "events")["last_message_id"], m["id"] - 1)


class DuplicateProcessingTests(PipelineTestBase):

    def test_second_run_is_noop(self):
        self.say("Do you have 300 sqft of Volakas White?")
        self.process()
        calls_before = {k: len(v) for k, v in self.ai.calls.items()}

        result = self.process()

        self.assertEqual(result["status"], "up_to_date")
        self.assertEqual({k: len(v) for k, v in self.ai.calls.items()}, calls_before)
        self.assertEqual(len(ops.get_conversation_events(self.conv["id"])), 1)
        self.assertEqual(len(ops.get_customer_memories(self.customer["id"])), 1)

    def test_only_new_messages_sent_to_ai(self):
        self.say("Do you have 300 sqft of Volakas White?")
        self.process()
        m2 = self.say("Please confirm the order for 200 sqft of Statuario.")
        self.process()
        self.assertEqual(self.ai.calls["events"][-1], [m2["id"]])
        self.assertEqual(self.ai.calls["summary"][-1], [m2["id"]])
        self.assertEqual(len(ops.get_conversation_events(self.conv["id"])), 2)

    def test_reprocessing_same_messages_does_not_duplicate_events(self):
        self.say("Do you have 300 sqft of Volakas White?")
        self.process()
        # Simulate a lost cursor: the same message is extracted again.
        ops.set_processing_state(self.conv["id"], "events", "success", last_message_id=0)
        result = self.process(only=["events"])
        self.assertEqual(result["components"]["events"]["events_created"], 0)
        self.assertEqual(result["components"]["events"]["events_duplicate"], 1)
        self.assertEqual(len(ops.get_conversation_events(self.conv["id"])), 1)

    def test_batching_with_has_more(self):
        ids = [self.say(f"Do you have 10{i} sqft of Volakas White?")["id"] for i in range(3)]
        first = self.process(batch_size=2)
        self.assertTrue(first["components"]["events"]["has_more"])
        self.assertEqual(self.ai.calls["events"], [ids[:2]])
        second = self.process(batch_size=2)
        self.assertFalse(second["components"]["events"]["has_more"])
        self.assertEqual(self.ai.calls["events"][-1], [ids[2]])

    def test_concurrent_processing_rejected(self):
        self.say("Do you have 300 sqft of Volakas White?")
        lock = intelligence._lock_for(self.conv["id"])
        lock.acquire()
        try:
            with self.assertRaises(intelligence.ProcessingInProgressError):
                self.process()
        finally:
            lock.release()

    def test_legacy_summary_cursor_used_for_memory(self):
        m1 = self.say("Do you have 300 sqft of Volakas White?")
        ops.save_conversation_summary(self.conv["id"], "legacy", m1["id"], 1)
        m2 = self.say("Price of Statuario?")
        self.process()
        self.assertEqual(self.ai.calls["memory"], [[m2["id"]]])
        # Events had no legacy pipeline, so history is backfilled.
        self.assertEqual(self.ai.calls["events"], [[m1["id"], m2["id"]]])


class PartialFailureTests(PipelineTestBase):

    def test_event_failure_isolated_and_retried(self):
        m1 = self.say("Do you have 300 sqft of Volakas White?")
        self.ai.fail = {"events"}

        result = self.process()

        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["components"]["events"]["status"], "failed")
        self.assertEqual(result["components"]["events"]["error"], "RuntimeError")
        self.assertEqual(result["components"]["summary"]["status"], "processed")
        self.assertEqual(result["components"]["memory"]["status"], "processed")

        # Original message and other components' output survive.
        self.assertEqual(len(ops.get_conversation_messages(self.conv["id"])), 1)
        self.assertIsNotNone(ops.get_conversation_summary(self.conv["id"]))
        self.assertEqual(len(ops.get_customer_memories(self.customer["id"])), 1)

        state = ops.get_processing_state(self.conv["id"], "events")
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["failure_count"], 1)
        self.assertIn("events boom", state["last_error"])

        # Retry: only events reprocess the same message.
        self.ai.fail = set()
        summary_calls = len(self.ai.calls["summary"])
        retry = self.process()
        self.assertEqual(retry["components"]["events"]["status"], "processed")
        self.assertEqual(retry["components"]["summary"]["status"], "up_to_date")
        self.assertEqual(len(self.ai.calls["summary"]), summary_calls)
        self.assertEqual(self.ai.calls["events"][-1], [m1["id"]])
        self.assertEqual(ops.get_processing_state(self.conv["id"], "events")["status"], "success")

    def test_all_components_fail_messages_kept(self):
        self.say("Do you have 300 sqft of Volakas White?")
        self.ai.fail = {"summary", "memory", "events"}
        result = self.process()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(ops.get_conversation_messages(self.conv["id"])), 1)
        self.assertIsNone(ops.get_conversation_summary(self.conv["id"]))
        self.assertEqual(ops.get_conversation_events(self.conv["id"]), [])

    def test_event_batch_is_atomic(self):
        good = self.say("Do you have 300 sqft of Volakas White?")
        other_conv = ops.create_conversation(self.customer["id"])
        foreign = self.say("Price?", conv=other_conv)

        with self.assertRaises(ValueError):
            ops.save_business_events_batch(
                self.customer["id"], self.conv["id"],
                [
                    {"source_message_id": good["id"], "event_type": "product_enquiry", "title": "ok"},
                    {"source_message_id": foreign["id"], "event_type": "product_enquiry", "title": "bad"},
                ],
                processed_through_message_id=good["id"],
            )

        self.assertEqual(ops.get_conversation_events(self.conv["id"]), [])
        self.assertIsNone(ops.get_processing_state(self.conv["id"], "events"))


class InvalidReferenceTests(PipelineTestBase):

    def test_unknown_conversation(self):
        with self.assertRaises(intelligence.ConversationNotFoundError):
            self.process({"id": 9999, "customer_id": None})

    def test_message_from_other_conversation_rejected(self):
        other_conv = ops.create_conversation(self.customer["id"])
        foreign = self.say("Price?", conv=other_conv)
        with self.assertRaises(intelligence.InvalidMessageReferenceError):
            self.process(new_message_ids=[foreign["id"]])
        self.assertEqual(self.ai.calls["summary"], [])

    def test_unknown_component_rejected(self):
        with self.assertRaises(ValueError):
            self.process(only=["bogus"])

    def test_event_for_wrong_customer_rejected(self):
        other = ops.add_customer("Other", "9100000002")
        m = self.say("Do you have 300 sqft of Volakas White?")
        with self.assertRaises(ValueError):
            ops.save_business_event(other["id"], self.conv["id"], m["id"],
                                    "product_enquiry", "x")


class MultipleConversationTests(PipelineTestBase):

    def test_conversations_distinct_memories_shared(self):
        conv2 = ops.create_conversation(self.customer["id"])
        a = self.say("Do you have 300 sqft of Volakas White?")
        b = self.say("Please confirm the order for 200 sqft of Statuario.", conv=conv2)

        self.process()
        # conv2 untouched by processing conv1
        self.assertIsNone(ops.get_processing_state(conv2["id"], "events"))
        self.process(conv2)

        s1 = ops.get_conversation_summary(self.conv["id"])["summary"]
        s2 = ops.get_conversation_summary(conv2["id"])["summary"]
        self.assertIn(str(a["id"]), s1)
        self.assertNotIn(str(b["id"]), s1)
        self.assertIn(str(b["id"]), s2)

        e1 = ops.get_conversation_events(self.conv["id"])
        e2 = ops.get_conversation_events(conv2["id"])
        self.assertEqual([e["event_type"] for e in e1], ["product_enquiry"])
        self.assertEqual([e["event_type"] for e in e2], ["order_confirmation"])
        self.assertEqual(len(ops.get_customer_events(self.customer["id"])), 2)

        # Customer-level memories are shared across conversations.
        memories = ops.get_customer_memory_history(self.customer["id"])
        self.assertEqual({m["conversation_id"] for m in memories}, {self.conv["id"], conv2["id"]})
        self.assertEqual(len(ops.get_customer_memories(self.customer["id"])), 2)


class MemoryConsolidationTests(PipelineTestBase):

    def test_update_supersedes_atomically_with_source(self):
        m1 = self.say("Need 100 sqft of Italian marble")
        self.process()
        old = ops.get_customer_memories(self.customer["id"])[0]

        m2 = self.say("Actually I want 100 sqft of Turkish marble")
        self.ai.memory_decisions = [{
            "new_memory_index": 0, "action": "update",
            "existing_memory_id": old["id"], "reason": "changed",
        }]
        result = self.process(only=["memory"])

        self.assertEqual(result["components"]["memory"]["memory_actions"]["update"], 1)
        active = ops.get_customer_memories(self.customer["id"])
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["source_message_id"], m2["id"])
        self.assertIn("Turkish", active[0]["content"])

        history = {m["id"]: m for m in ops.get_customer_memory_history(self.customer["id"])}
        self.assertEqual(history[old["id"]]["status"], "superseded")
        self.assertEqual(history[old["id"]]["superseded_by_id"], active[0]["id"])
        self.assertEqual(history[old["id"]]["source_message_id"], m1["id"])

    def test_no_change_creates_nothing(self):
        self.say("Need 100 sqft of Italian marble")
        self.process()
        old = ops.get_customer_memories(self.customer["id"])[0]
        self.say("Again, need 100 sqft of Italian marble")
        self.ai.memory_decisions = [{
            "new_memory_index": 0, "action": "no_change",
            "existing_memory_id": old["id"], "reason": "same",
        }]
        self.process(only=["memory"])
        self.assertEqual(len(ops.get_customer_memory_history(self.customer["id"])), 1)

    def test_memory_with_foreign_source_dropped(self):
        self.say("Need 100 sqft of Italian marble")
        original = self.ai.extract_memories
        self.ai.extract_memories = lambda msgs: original(msgs) + [
            MemoryFact(memory_type="context", content="Invented",
                       source_message_id=9999, confidence=0.9)
        ]
        self.process(only=["memory"])
        contents = [m["content"] for m in ops.get_customer_memories(self.customer["id"])]
        self.assertNotIn("Invented", contents)
        self.assertEqual(len(contents), 1)


if __name__ == "__main__":
    unittest.main()
