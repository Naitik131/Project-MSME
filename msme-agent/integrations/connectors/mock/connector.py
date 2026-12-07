"""Mock connector: a deterministic, in-memory stand-in for an external system.

Demonstrates the full lifecycle (connect, read, write, sync) with no network
and no credentials. "send_message" only records an entry in a simulated
outbox; nothing leaves the application.

State is per workspace and per process (reset on restart).
"""
from datetime import datetime, timezone

from integrations.base import BaseConnector
from integrations.models import ConnectorSpec, OperationResult, OperationSpec, SyncResult
from integrations.registry import register

CONTACTS = (
    {"id": "mock-c1", "name": "Mock Contact A", "phone": "+91-90000-00001"},
    {"id": "mock-c2", "name": "Mock Contact B", "phone": "+91-90000-00002"},
    {"id": "mock-c3", "name": "Mock Contact C", "phone": "+91-90000-00003"},
)

# Deterministic mock stock list (sqft). No prices: pricing is never exposed
# by this tool. "stock_verified": False simulates a stale/uncounted entry.
INVENTORY = (
    {"sku": "MK-VW", "product": "Volakas White", "available_sqft": 650.0,
     "stock_verified": True, "last_counted": "2026-12-01"},
    {"sku": "MK-ST", "product": "Statuario", "available_sqft": 200.0,
     "stock_verified": True, "last_counted": "2026-12-01"},
    {"sku": "MK-BG", "product": "Black Galaxy", "available_sqft": 0.0,
     "stock_verified": True, "last_counted": "2026-12-01"},
    {"sku": "MK-CW", "product": "Carrara White", "available_sqft": 1200.0,
     "stock_verified": False, "last_counted": "2026-09-15"},
)


def _norm(text) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in str(text or "").lower()).split())


def find_inventory(product: str) -> list[dict]:
    query = _norm(product)
    if len(query) < 3:
        return []
    exact = [i for i in INVENTORY if _norm(i["product"]) == query]
    if exact:
        return exact
    return [i for i in INVENTORY
            if _norm(i["product"]) in query or query in _norm(i["product"])]


_STATE: dict[int, dict] = {}


def _state(workspace_id: int) -> dict:
    return _STATE.setdefault(workspace_id, {
        "records": {},          # external_id -> record
        "by_key": {},           # idempotency_key -> external_id
        "fail_next_writes": 0,  # test/demo failure injection
        "fail_next_reads": 0,
        "unverified_next_writes": 0,
        "write_calls": 0,
    })


def reset_mock_state() -> None:
    """Testing helper."""
    _STATE.clear()


def inject_failures(workspace_id: int, writes: int = 0, unverified: int = 0, reads: int = 0) -> None:
    """Testing helper: make the next N writes/reads fail, or writes succeed unverifiably."""
    state = _state(workspace_id)
    state["fail_next_writes"] = writes
    state["unverified_next_writes"] = unverified
    state["fail_next_reads"] = reads


@register
class MockConnector(BaseConnector):
    spec = ConnectorSpec(
        provider="mock",
        display_name="Mock Connector",
        description="Simulated external system for testing the integration and action lifecycle. "
                    "Nothing is sent outside the application.",
        operations=(
            OperationSpec("list_contacts", "read", "List contacts in the mock system."),
            OperationSpec("get_record", "read", "Read a record previously written to the mock system."),
            OperationSpec("check_inventory", "read", "Look up current stock for a product (no prices)."),
            OperationSpec("create_note", "write", "Create a note record in the mock system."),
            OperationSpec("send_message", "write", "Record a message in a simulated outbox (not delivered)."),
        ),
        supports_sync=True,
        requires_credentials=False,
    )

    @property
    def _s(self) -> dict:
        return _state(self.context.workspace_id)

    def get_status(self):
        return {"reachable": True, "records": len(self._s["records"])}

    def read(self, operation, params):
        if operation == "list_contacts":
            return OperationResult(ok=True, verified=True, data={"contacts": list(CONTACTS)})
        if operation == "check_inventory":
            if self._s["fail_next_reads"] > 0:
                self._s["fail_next_reads"] -= 1
                return OperationResult(ok=False, error="Mock inventory system temporarily unavailable.")
            matches = find_inventory(params.get("product"))
            data = {"query": params.get("product"), "found": len(matches) == 1,
                    "ambiguous": len(matches) > 1,
                    "candidates": [m["product"] for m in matches] if len(matches) > 1 else []}
            if len(matches) == 1:
                data.update(matches[0], unit="sqft")
            return OperationResult(ok=True, verified=True, data=data,
                                   external_id=matches[0]["sku"] if len(matches) == 1 else None)
        if operation == "get_record":
            record = self._s["records"].get(params.get("external_id"))
            if record is None:
                return OperationResult(ok=False, error="Record not found.")
            return OperationResult(ok=True, verified=True, data=dict(record),
                                   external_id=record["external_id"])
        return super().read(operation, params)

    def write(self, operation, payload, idempotency_key):
        if operation not in ("create_note", "send_message"):
            return super().write(operation, payload, idempotency_key)

        s = self._s
        s["write_calls"] += 1

        # Idempotent: the same key never creates a second external record.
        existing_id = s["by_key"].get(idempotency_key)
        if existing_id is None:
            if s["fail_next_writes"] > 0:
                s["fail_next_writes"] -= 1
                return OperationResult(ok=False, error="Mock system temporarily unavailable.")

            external_id = f"mock-{operation}-{len(s['records']) + 1}"
            s["records"][external_id] = {
                "external_id": external_id,
                "type": operation,
                "payload": dict(payload),
                "status": "simulated_sent" if operation == "send_message" else "created",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            s["by_key"][idempotency_key] = external_id
            existing_id = external_id

        if s["unverified_next_writes"] > 0:
            s["unverified_next_writes"] -= 1
            return OperationResult(ok=True, verified=False, external_id=existing_id)

        # Verify by reading the record back from the "external" system.
        check = self.read("get_record", {"external_id": existing_id})
        verified = check.ok and check.data.get("payload") == dict(payload)
        return OperationResult(
            ok=verified,
            verified=verified,
            external_id=existing_id,
            data=check.data if verified else {},
            error=None if verified else "Written record could not be verified.",
        )

    def sync(self):
        return SyncResult(ok=True, records_synced=len(CONTACTS) + len(self._s["records"]))
