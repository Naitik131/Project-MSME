"""Integration framework + action execution tests.

Temp SQLite, mock/test connectors only. No Gemini, no network.
Run: .venv/bin/python -m unittest test_integrations -v
"""
import json
import logging
import os
import unittest
from unittest import mock

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import func, select

from temp_db import TempDatabase, install_fake_agent_memory

install_fake_agent_memory()

import database.operations as ops  # noqa: E402
from actions import registry as action_registry, service as actions  # noqa: E402
from actions.registry import ActionDefinition  # noqa: E402
from api.app import app, get_workspace_id  # noqa: E402
from database.models import (  # noqa: E402
    ActionExecution,
    IntegrationCredential,
    Workspace,
)
from integrations import manager, registry  # noqa: E402
from integrations.base import BaseConnector  # noqa: E402
from integrations.connectors.mock import connector as mock_connector  # noqa: E402
from integrations.connectors.mock import inject_failures, reset_mock_state  # noqa: E402
from integrations.credentials import CredentialStoreError  # noqa: E402
from integrations.models import (  # noqa: E402
    ConnectorSpec,
    OperationResult,
    OperationSpec,
    SyncResult,
)
from services import audit  # noqa: E402
from services.errors import (  # noqa: E402
    ConflictError,
    InvalidReferenceError,
    NotFoundError,
    PermissionDeniedError,
)

WS = 1


class SecretConnector(BaseConnector):
    """Test connector that requires credentials and records what it received."""
    spec = ConnectorSpec(
        provider="secret_test",
        display_name="Secret Test",
        description="test",
        operations=(OperationSpec("ping", "read", "ping"),),
        requires_credentials=True,
    )
    seen = []

    def connect(self):
        SecretConnector.seen.append(self.context.credentials)
        ok = (self.context.credentials or {}).get("token") == "s3cret"
        return OperationResult(ok=ok, verified=ok, error=None if ok else "Bad token")


class BrokenConnector(BaseConnector):
    """Test connector whose operations raise / fail."""
    spec = ConnectorSpec(
        provider="broken_test",
        display_name="Broken Test",
        description="test",
        operations=(OperationSpec("explode", "write", "raises"),),
        supports_sync=True,
    )

    def write(self, operation, payload, idempotency_key):
        raise RuntimeError("token=abc leaked?")

    def sync(self):
        return SyncResult(ok=False, error="Upstream timeout")


class Empty(BaseModel):
    pass


class Base(unittest.TestCase):

    def setUp(self):
        self.db = TempDatabase().start()
        reset_mock_state()
        registry.register(SecretConnector)
        registry.register(BrokenConnector)
        self.broken_action = action_registry.register(ActionDefinition(
            name="broken.explode", description="t", input_model=Empty,
            provider="broken_test", operation="explode",
        ))
        SecretConnector.seen = []
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(logging.NOTSET)
        registry.unregister("secret_test")
        registry.unregister("broken_test")
        action_registry.unregister("broken.explode")
        self.db.stop()

    def connect_mock(self, permissions=("read", "write"), ws=WS):
        return manager.connect(ws, "mock", permissions=list(permissions))

    def audit_actions(self, entity_type=None):
        return [a["action"] for a in audit.list_audit(entity_type=entity_type, limit=500)]


class RegistryTests(Base):

    def test_mock_registered_with_capabilities(self):
        cls = registry.get("mock")
        self.assertIsNotNone(cls)
        spec = cls.get_capabilities()
        self.assertEqual(spec.permissions, ("read", "write"))
        self.assertTrue(spec.supports_sync)
        self.assertFalse(spec.requires_credentials)
        self.assertEqual(spec.operation("send_message").kind, "write")
        self.assertIsNone(spec.operation("delete_everything"))
        self.assertIn("mock", [c.spec.provider for c in registry.all_connectors()])
        self.assertIsNone(registry.get("gmail"))

    def test_duplicate_provider_rejected(self):
        class Other(BaseConnector):
            spec = ConnectorSpec("mock", "Other", "", ())
        with self.assertRaises(ValueError):
            registry.register(Other)

    def test_read_only_connector_permissions(self):
        self.assertEqual(SecretConnector.spec.permissions, ("read",))

    def test_action_definitions(self):
        names = {a.name: a for a in action_registry.all_actions()}
        self.assertEqual(names["mock.send_message"].permission, "write")
        self.assertTrue(names["mock.send_message"].requires_approval)
        self.assertFalse(names["mock.list_contacts"].requires_approval)
        with self.assertRaises(ValueError):  # writes must require approval
            action_registry.register(ActionDefinition(
                name="mock.unsafe", description="", input_model=Empty,
                provider="mock", operation="create_note", requires_approval=False))
        with self.assertRaises(ValueError):  # unknown operation
            action_registry.register(ActionDefinition(
                name="mock.bad", description="", input_model=Empty,
                provider="mock", operation="nope"))


class ConnectionTests(Base):

    def test_lifecycle(self):
        before = manager.get_integration(WS, "mock")
        self.assertEqual(before["status"], "not_connected")

        view = self.connect_mock(["read"])
        self.assertEqual(view["status"], "connected")
        self.assertEqual(view["permissions"], ["read"])
        self.assertIsNotNone(view["connected_at"])

        with self.assertRaises(ConflictError):
            self.connect_mock()

        view = manager.update_permissions(WS, "mock", ["write", "read"])
        self.assertEqual(view["permissions"], ["read", "write"])

        view = manager.disconnect(WS, "mock")
        self.assertEqual(view["status"], "disconnected")
        with self.assertRaises(ConflictError):
            manager.disconnect(WS, "mock")
        with self.assertRaises(ConflictError):
            manager.update_permissions(WS, "mock", ["read"])

        self.assertEqual(self.connect_mock()["status"], "connected")  # reconnect
        self.assertEqual(
            [a for a in self.audit_actions("integration")],
            ["integration.connected", "integration.disconnected",
             "integration.permissions_changed", "integration.connected"],
        )

    def test_validation(self):
        with self.assertRaises(InvalidReferenceError):
            self.connect_mock(["read", "admin"])
        with self.assertRaises(InvalidReferenceError):
            manager.connect(WS, "secret_test", permissions=["write"], secrets={"token": "s3cret"})
        with self.assertRaises(NotFoundError):
            manager.connect(WS, "gmail", permissions=["read"])
        with self.assertRaises(InvalidReferenceError):  # mock takes no credentials
            manager.connect(WS, "mock", permissions=["read"], secrets={"token": "x"})
        with self.assertRaises(NotFoundError):
            manager.connect(99, "mock", permissions=["read"])

    def test_sync_history(self):
        with self.assertRaises(PermissionDeniedError):  # not connected
            manager.sync(WS, "mock")
        self.connect_mock(["write"])
        with self.assertRaises(PermissionDeniedError):  # sync needs read
            manager.sync(WS, "mock")
        manager.update_permissions(WS, "mock", ["read", "write"])
        view = manager.sync(WS, "mock")
        self.assertEqual(view["last_sync_status"], "success")
        self.assertIsNotNone(view["last_sync_at"])
        self.assertEqual(view["recent_syncs"][0]["records_synced"], 3)

    def test_failed_sync_recorded(self):
        self.connect_mock(["read"])
        with mock.patch.object(mock_connector.MockConnector, "sync",
                               return_value=SyncResult(ok=False, error="Upstream timeout")):
            view = manager.sync(WS, "mock")
        self.assertEqual(view["last_sync_status"], "failed")
        self.assertEqual(view["last_error"], "Upstream timeout")
        self.assertIsNone(view["last_sync_at"])
        self.assertEqual(view["recent_syncs"][0]["records_synced"], 0)


class CredentialTests(Base):

    def test_refuses_without_key(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_CREDENTIAL_KEY": ""}):
            with self.assertRaises(CredentialStoreError):
                manager.connect(WS, "secret_test", permissions=["read"], secrets={"token": "s3cret"})

    def test_encrypted_and_never_exposed(self):
        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {"INTEGRATION_CREDENTIAL_KEY": key}):
            with self.assertRaises(InvalidReferenceError):  # required
                manager.connect(WS, "secret_test", permissions=["read"])
            view = manager.connect(WS, "secret_test", permissions=["read"], secrets={"token": "s3cret"})
            self.assertEqual(view["status"], "connected")
            self.assertTrue(view["has_credentials"])
            self.assertEqual(SecretConnector.seen[-1], {"token": "s3cret"})

            dumped = json.dumps(manager.list_integrations(WS), default=str)
            self.assertNotIn("s3cret", dumped)
            self.assertNotIn("cred_", dumped)
            self.assertNotIn("s3cret", json.dumps(audit.list_audit(), default=str))
            with ops.SessionLocal() as s:
                row = s.scalars(select(IntegrationCredential)).one()
                self.assertNotIn("s3cret", row.ciphertext)

            manager.disconnect(WS, "secret_test")
            with ops.SessionLocal() as s:
                self.assertEqual(s.scalar(select(func.count(IntegrationCredential.id))), 0)

    def test_bad_credentials_mark_error(self):
        key = Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {"INTEGRATION_CREDENTIAL_KEY": key}):
            view = manager.connect(WS, "secret_test", permissions=["read"], secrets={"token": "wrong"})
        self.assertEqual(view["status"], "error")
        self.assertEqual(view["last_error"], "Bad token")
        self.assertIn("integration.connect_failed", self.audit_actions("integration"))


class WorkspaceIsolationTests(Base):

    def setUp(self):
        super().setUp()
        manager.list_integrations(WS)
        with ops.SessionLocal() as s:
            s.add(Workspace(id=2, name="Other"))
            s.commit()

    def test_connections_are_scoped(self):
        self.connect_mock(ws=1)
        self.assertEqual(manager.get_integration(2, "mock")["status"], "not_connected")
        manager.connect(2, "mock", permissions=["read"])
        manager.disconnect(1, "mock")
        self.assertEqual(manager.get_integration(2, "mock")["status"], "connected")
        self.assertEqual(manager.get_integration(1, "mock")["status"], "disconnected")

    def test_actions_are_scoped(self):
        self.connect_mock(ws=1)
        action, _ = actions.propose(1, "mock.list_contacts")
        self.assertEqual(actions.list_actions(2), [])
        for call in (actions.get_action, actions.execute, actions.approve, actions.reject):
            with self.assertRaises(NotFoundError):
                call(2, action["id"])
        # Same idempotency key in another workspace is a different action.
        a1, _ = actions.propose(1, "mock.create_note", {"subject": "x"}, idempotency_key="k")
        a2, created = actions.propose(2, "mock.create_note", {"subject": "x"}, idempotency_key="k")
        self.assertTrue(created)
        self.assertNotEqual(a1["id"], a2["id"])

    def test_permission_from_own_workspace_only(self):
        self.connect_mock(ws=1)
        action, _ = actions.propose(2, "mock.list_contacts")
        with self.assertRaises(PermissionDeniedError):
            actions.execute(2, action["id"])


class ActionLifecycleTests(Base):

    def test_read_action_without_approval(self):
        self.connect_mock(["read"])
        # Agent-initiated: conservative default policy requires approval.
        agent_action, _ = actions.propose(WS, "mock.list_contacts", initiated_by="sales_agent")
        self.assertEqual(agent_action["status"], "awaiting_approval")
        self.assertEqual(agent_action["initiated_by"], "sales_agent")
        action, created = actions.propose(WS, "mock.list_contacts", idempotency_key="owner")
        self.assertTrue(created)
        self.assertEqual(action["status"], "proposed")
        done = actions.execute(WS, action["id"])
        self.assertEqual(done["status"], "completed")
        self.assertEqual(len(done["result"]["data"]["contacts"]), 3)
        self.assertEqual(done["attempts"], 1)
        self.assertEqual(self.audit_actions("action"), ["action.completed", "action.proposed", "action.proposed"])

    def test_write_action_requires_approval(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.send_message", {"to": "mock-c1", "body": "Hello"})
        self.assertEqual(action["status"], "awaiting_approval")
        with self.assertRaises(ConflictError):
            actions.execute(WS, action["id"])
        self.assertEqual(mock_connector._state(WS)["write_calls"], 0)

        approved = actions.approve(WS, action["id"], notes="ok")
        self.assertEqual((approved["status"], approved["decided_by"]), ("approved", "owner"))
        self.assertEqual(actions.approve(WS, action["id"])["status"], "approved")  # idempotent

        done = actions.execute(WS, action["id"])
        self.assertEqual(done["status"], "completed")
        external_id = done["result"]["external_id"]
        record = mock_connector._state(WS)["records"][external_id]
        self.assertEqual(record["status"], "simulated_sent")
        self.assertEqual(self.audit_actions("action"),
                         ["action.completed", "action.approved", "action.proposed"])

    def test_reject(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        self.assertEqual(actions.reject(WS, action["id"], "no")["status"], "rejected")
        with self.assertRaises(ConflictError):
            actions.approve(WS, action["id"])
        with self.assertRaises(ConflictError):
            actions.execute(WS, action["id"])

    def test_invalid_proposals(self):
        with self.assertRaises(InvalidReferenceError):
            actions.propose(WS, "gmail.send")
        with self.assertRaises(InvalidReferenceError):
            actions.propose(WS, "mock.create_note", {})
        with self.assertRaises(InvalidReferenceError):
            actions.propose(WS, "mock.create_note", {"subject": "x", "credentials": "steal"})
        with self.assertRaises(InvalidReferenceError):
            actions.propose(WS, "mock.create_note", {"subject": "x"}, recommendation_id=999)
        with self.assertRaises(InvalidReferenceError):
            actions.propose(WS, "mock.create_note", {"subject": "x"}, task_id=999)

    def test_links_to_existing_recommendation_and_task(self):
        from services import tasks
        customer = ops.add_customer("C", "1")
        task = tasks.create_task(title="Follow up", customer_id=customer["id"])
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"},
                                    task_id=task["id"], source_type="task")
        self.assertEqual(action["task_id"], task["id"])


class PermissionTests(Base):

    def test_execution_checks_permissions(self):
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "Hi"})
        actions.approve(WS, action["id"])

        with self.assertRaises(PermissionDeniedError):  # not connected
            actions.execute(WS, action["id"])

        self.connect_mock(["read"])
        with self.assertRaises(PermissionDeniedError):  # write not granted
            actions.execute(WS, action["id"])
        self.assertEqual(actions.get_action(WS, action["id"])["status"], "approved")
        self.assertEqual(actions.get_action(WS, action["id"])["attempts"], 0)
        self.assertEqual(self.audit_actions("action").count("action.blocked"), 2)
        self.assertEqual(mock_connector._state(WS)["write_calls"], 0)

        manager.update_permissions(WS, "mock", ["read", "write"])
        self.assertEqual(actions.execute(WS, action["id"])["status"], "completed")

    def test_disconnect_blocks_execution(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.list_contacts")
        manager.disconnect(WS, "mock")
        with self.assertRaises(PermissionDeniedError):
            actions.execute(WS, action["id"])


class ExecutionFailureTests(Base):

    def test_failure_then_retry(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        actions.approve(WS, action["id"])
        inject_failures(WS, writes=1)

        failed = actions.execute(WS, action["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["attempts"], 1)
        self.assertIn("unavailable", failed["error"])
        self.assertIsNone(failed["result"])

        done = actions.execute(WS, action["id"])
        self.assertEqual(done["status"], "completed")
        self.assertEqual(done["attempts"], 2)
        self.assertIsNone(done["error"])
        self.assertEqual(len(mock_connector._state(WS)["records"]), 1)
        self.assertEqual(self.audit_actions("action")[:2], ["action.completed", "action.failed"])

    def test_retry_limit(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        actions.approve(WS, action["id"])
        inject_failures(WS, writes=5)
        for _ in range(actions.MAX_ATTEMPTS):
            self.assertEqual(actions.execute(WS, action["id"])["status"], "failed")
        with self.assertRaises(ConflictError):
            actions.execute(WS, action["id"])

    def test_unverified_result_is_not_success(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        actions.approve(WS, action["id"])
        inject_failures(WS, unverified=1)
        failed = actions.execute(WS, action["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertIn("did not confirm", failed["error"])
        # The external write did happen; the retry must not create a duplicate.
        done = actions.execute(WS, action["id"])
        self.assertEqual(done["status"], "completed")
        self.assertEqual(len(mock_connector._state(WS)["records"]), 1)

    def test_connector_exception_is_contained(self):
        manager.connect(WS, "broken_test", permissions=["write"])
        action, _ = actions.propose(WS, "broken.explode")
        actions.approve(WS, action["id"])
        failed = actions.execute(WS, action["id"])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"], "Execution error (RuntimeError).")
        self.assertNotIn("token", json.dumps(audit.list_audit(), default=str))


class IdempotencyTests(Base):

    def test_duplicate_proposals(self):
        a1, c1 = actions.propose(WS, "mock.create_note", {"subject": "x"})
        a2, c2 = actions.propose(WS, "mock.create_note", {"subject": "x"})
        self.assertEqual((c1, c2), (True, False))
        self.assertEqual(a1["id"], a2["id"])
        a3, c3 = actions.propose(WS, "mock.create_note", {"subject": "x"}, idempotency_key="second")
        self.assertTrue(c3)
        self.assertNotEqual(a3["id"], a1["id"])
        self.assertEqual(self.audit_actions("action").count("action.proposed"), 2)

    def test_completed_action_never_reruns(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        actions.approve(WS, action["id"])
        first = actions.execute(WS, action["id"])
        calls = mock_connector._state(WS)["write_calls"]
        again = actions.execute(WS, action["id"])
        self.assertEqual(again["result"], first["result"])
        self.assertEqual(again["attempts"], 1)
        self.assertEqual(mock_connector._state(WS)["write_calls"], calls)
        self.assertEqual(self.audit_actions("action").count("action.completed"), 1)

    def test_executing_action_cannot_be_claimed_twice(self):
        self.connect_mock()
        action, _ = actions.propose(WS, "mock.create_note", {"subject": "x"})
        actions.approve(WS, action["id"])
        with ops.SessionLocal() as s:
            s.get(ActionExecution, action["id"]).status = "executing"
            s.commit()
        with self.assertRaises(ConflictError):
            actions.execute(WS, action["id"])
        self.assertEqual(mock_connector._state(WS)["write_calls"], 0)


class IntegrationApiTests(Base):

    def setUp(self):
        super().setUp()
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        app.dependency_overrides.clear()
        super().tearDown()

    def test_integration_endpoints(self):
        r = self.client.get("/integrations")
        self.assertEqual(r.status_code, 200)
        mock_view = next(i for i in r.json() if i["provider"] == "mock")
        self.assertEqual(mock_view["status"], "not_connected")
        self.assertEqual([o["name"] for o in mock_view["operations"]],
                         ["list_contacts", "get_record", "check_inventory", "create_note", "send_message"])

        r = self.client.post("/integrations/mock/connect", json={"permissions": ["read"]})
        self.assertEqual((r.status_code, r.json()["status"]), (200, "connected"))
        self.assertEqual(self.client.post("/integrations/mock/connect", json={}).status_code, 409)
        r = self.client.put("/integrations/mock/permissions", json={"permissions": ["read", "write"]})
        self.assertEqual(r.json()["permissions"], ["read", "write"])
        r = self.client.post("/integrations/mock/sync")
        self.assertEqual(r.json()["recent_syncs"][0]["status"], "success")
        r = self.client.post("/integrations/mock/disconnect")
        self.assertEqual(r.json()["status"], "disconnected")

        self.assertEqual(self.client.get("/integrations/gmail").status_code, 404)
        self.assertEqual(self.client.post("/integrations/mock/connect",
                                          json={"permissions": ["admin"]}).status_code, 422)
        self.assertEqual(self.client.post("/integrations/mock/sync").status_code, 403)
        self.assertNotIn("credential_ref", self.client.get("/integrations").text)

        audit_r = self.client.get("/audit", params={"entity_type": "integration"})
        self.assertEqual(audit_r.status_code, 200)
        self.assertEqual(len(audit_r.json()), 3)

    def test_credentials_not_configured_is_503(self):
        with mock.patch.dict(os.environ, {"INTEGRATION_CREDENTIAL_KEY": ""}):
            r = self.client.post("/integrations/secret_test/connect",
                                 json={"permissions": ["read"], "credentials": {"token": "s3cret"}})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("s3cret", r.text)

    def test_action_endpoints(self):
        self.client.post("/integrations/mock/connect", json={"permissions": ["read", "write"]})
        defs = {d["name"]: d for d in self.client.get("/actions/definitions").json()}
        self.assertIn("subject", defs["mock.create_note"]["input_schema"]["properties"])

        body = {"action_name": "mock.send_message", "input": {"to": "mock-c2", "body": "Hi"}}
        r = self.client.post("/actions", json=body)
        self.assertEqual(r.status_code, 201)
        action_id = r.json()["id"]
        r = self.client.post("/actions", json=body)
        self.assertEqual((r.status_code, r.json()["created"]), (200, False))

        self.assertEqual(self.client.post(f"/actions/{action_id}/execute").status_code, 409)
        self.assertEqual(self.client.post(f"/actions/{action_id}/approve", json={"notes": "go"}).status_code, 200)
        r = self.client.post(f"/actions/{action_id}/execute")
        self.assertEqual(r.json()["status"], "completed")
        self.assertEqual(self.client.get(f"/actions/{action_id}").json()["status"], "completed")
        self.assertEqual(len(self.client.get("/actions", params={"status": "completed"}).json()), 1)
        self.assertEqual(self.client.get("/actions", params={"status": "bogus"}).status_code, 422)
        self.assertEqual(self.client.get("/actions/999").status_code, 404)
        self.assertEqual(self.client.post("/actions", json={"action_name": "mock.create_note",
                                                            "input": {}}).status_code, 422)
        actions_audit = self.client.get("/audit", params={"entity_type": "action"}).json()
        self.assertEqual([a["action"] for a in actions_audit],
                         ["action.completed", "action.approved", "action.proposed"])

        self.client.put("/integrations/mock/permissions", json={"permissions": ["read"]})
        r = self.client.post("/actions", json={"action_name": "mock.create_note", "input": {"subject": "x"}})
        self.client.post(f"/actions/{r.json()['id']}/approve")
        self.assertEqual(self.client.post(f"/actions/{r.json()['id']}/execute").status_code, 403)

    def test_workspace_dependency_scopes_api(self):
        self.client.post("/integrations/mock/connect", json={"permissions": ["read"]})
        with ops.SessionLocal() as s:
            s.add(Workspace(id=2, name="Other"))
            s.commit()
        app.dependency_overrides[get_workspace_id] = lambda: 2
        mock_view = next(i for i in self.client.get("/integrations").json() if i["provider"] == "mock")
        self.assertEqual(mock_view["status"], "not_connected")


if __name__ == "__main__":
    unittest.main()
