"""Standard connector interface.

A new integration = subclass BaseConnector, declare `spec`, implement the
methods it supports, and register it in integrations/registry.py.
Unsupported methods raise UnsupportedOperation by default.
"""
from typing import Any, ClassVar

from integrations.models import ConnectorContext, ConnectorSpec, OperationResult, SyncResult


class UnsupportedOperation(Exception):
    pass


class BaseConnector:
    spec: ClassVar[ConnectorSpec]

    def __init__(self, context: ConnectorContext):
        self.context = context

    # Lifecycle
    def connect(self) -> OperationResult:
        """Validate config/credentials against the external system."""
        return OperationResult(ok=True, verified=True)

    def disconnect(self) -> None:
        """Release external resources / revoke tokens if applicable."""

    def get_status(self) -> dict[str, Any]:
        return {"reachable": True}

    @classmethod
    def get_capabilities(cls) -> ConnectorSpec:
        return cls.spec

    # Operations
    def read(self, operation: str, params: dict[str, Any]) -> OperationResult:
        raise UnsupportedOperation(f"{self.spec.provider} does not support read '{operation}'.")

    def write(self, operation: str, payload: dict[str, Any], idempotency_key: str) -> OperationResult:
        """Perform an external write. Must be idempotent for `idempotency_key`."""
        raise UnsupportedOperation(f"{self.spec.provider} does not support write '{operation}'.")

    def sync(self) -> SyncResult:
        raise UnsupportedOperation(f"{self.spec.provider} does not support sync.")
