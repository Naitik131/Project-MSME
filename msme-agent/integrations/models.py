"""Plain data types shared by connectors, the manager and the action service.

Database tables live in database/models.py (single metadata for migrate.py).
"""
from dataclasses import dataclass, field
from typing import Any, Literal

Permission = Literal["read", "write"]
PERMISSIONS: tuple[str, ...] = ("read", "write")


@dataclass(frozen=True)
class OperationSpec:
    """A single operation a connector supports, e.g. read 'list_contacts'."""
    name: str
    kind: Permission            # permission required to run it
    description: str


@dataclass(frozen=True)
class ConnectorSpec:
    provider: str
    display_name: str
    description: str
    operations: tuple[OperationSpec, ...]
    supports_sync: bool = False
    requires_credentials: bool = False

    @property
    def permissions(self) -> tuple[str, ...]:
        """Permissions this connector can be granted (derived from operations)."""
        kinds = {op.kind for op in self.operations}
        if self.supports_sync:
            kinds.add("read")
        return tuple(p for p in PERMISSIONS if p in kinds)

    def operation(self, name: str) -> OperationSpec | None:
        return next((op for op in self.operations if op.name == name), None)


@dataclass
class OperationResult:
    """Outcome reported by a connector.

    `verified` must be True only when the connector has confirmed the effect
    (e.g. read the written record back). Unverified results are treated as
    failures by the action service.
    """
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    external_id: str | None = None
    verified: bool = False
    error: str | None = None


@dataclass
class SyncResult:
    ok: bool
    records_synced: int = 0
    error: str | None = None


@dataclass
class ConnectorContext:
    """Everything a connector instance may use. Built only by the manager."""
    workspace_id: int
    config: dict[str, Any]
    credentials: dict[str, Any] | None = None
