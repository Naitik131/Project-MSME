"""Workspace-scoped integration management.

The only module that instantiates connectors with credentials. Callers
(API, action service, future agents) get connection *metadata* only.
"""
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from database import operations as ops
from database.models import (
    DEFAULT_WORKSPACE_ID,
    IntegrationConnection,
    IntegrationSyncRun,
    Workspace,
)
from integrations import credentials, registry
from integrations.base import BaseConnector, UnsupportedOperation
from integrations.models import ConnectorContext
from services import audit
from services.errors import ConflictError, InvalidReferenceError, NotFoundError, PermissionDeniedError

logger = logging.getLogger("msme.integrations")


def _now():
    return datetime.now(timezone.utc)


def ensure_workspace(session, workspace_id: int) -> None:
    if session.get(Workspace, workspace_id) is None:
        if workspace_id != DEFAULT_WORKSPACE_ID:
            raise NotFoundError(f"Workspace {workspace_id} not found.")
        session.add(Workspace(id=DEFAULT_WORKSPACE_ID, name="Default workspace"))
        session.flush()


def _connector_cls(provider: str) -> type[BaseConnector]:
    cls = registry.get(provider)
    if cls is None:
        raise NotFoundError(f"Unknown integration provider '{provider}'.")
    return cls


def _get_connection(session, workspace_id, provider):
    return session.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.workspace_id == workspace_id,
            IntegrationConnection.provider == provider,
        )
    )


def _validate_permissions(cls, permissions):
    permissions = sorted(set(permissions))
    allowed = set(cls.spec.permissions)
    invalid = set(permissions) - allowed
    if invalid:
        raise InvalidReferenceError(
            f"{cls.spec.display_name} does not support permissions {sorted(invalid)}; "
            f"allowed: {sorted(allowed)}."
        )
    return permissions


def _view(cls, conn, sync_runs=None):
    """Public representation. Never includes credentials or credential refs."""
    spec = cls.spec
    return {
        "provider": spec.provider,
        "display_name": spec.display_name,
        "description": spec.description,
        "supports_sync": spec.supports_sync,
        "requires_credentials": spec.requires_credentials,
        "available_permissions": list(spec.permissions),
        "operations": [
            {"name": op.name, "kind": op.kind, "description": op.description}
            for op in spec.operations
        ],
        "status": conn.status if conn else "not_connected",
        "permissions": json.loads(conn.permissions) if conn else [],
        "has_credentials": bool(conn and conn.credential_ref),
        "connected_at": conn.connected_at if conn else None,
        "last_sync_at": conn.last_sync_at if conn else None,
        "last_sync_status": conn.last_sync_status if conn else None,
        "last_error": conn.last_error if conn else None,
        "updated_at": conn.updated_at if conn else None,
        "recent_syncs": sync_runs or [],
    }


def _sync_runs(session, connection_id, limit=5):
    runs = session.scalars(
        select(IntegrationSyncRun)
        .where(IntegrationSyncRun.connection_id == connection_id)
        .order_by(IntegrationSyncRun.id.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "status": r.status,
            "records_synced": r.records_synced,
            "error": r.error,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
        }
        for r in runs
    ]


def build_connector(session, workspace_id: int, conn: IntegrationConnection) -> BaseConnector:
    """Internal: instantiate a connector with decrypted credentials."""
    cls = _connector_cls(conn.provider)
    secrets = None
    if conn.credential_ref:
        secrets = credentials.get(session, workspace_id, conn.credential_ref)
    return cls(ConnectorContext(
        workspace_id=workspace_id,
        config=json.loads(conn.config or "{}"),
        credentials=secrets,
    ))


# Public API

def list_integrations(workspace_id: int) -> list[dict]:
    with ops.SessionLocal() as session:
        result = []
        for cls in registry.all_connectors():
            conn = _get_connection(session, workspace_id, cls.spec.provider)
            runs = _sync_runs(session, conn.id) if conn else []
            result.append(_view(cls, conn, runs))
        return result


def get_integration(workspace_id: int, provider: str) -> dict:
    cls = _connector_cls(provider)
    with ops.SessionLocal() as session:
        conn = _get_connection(session, workspace_id, provider)
        return _view(cls, conn, _sync_runs(session, conn.id) if conn else [])


def connect(workspace_id: int, provider: str, permissions=None, config=None, secrets=None) -> dict:
    cls = _connector_cls(provider)
    permissions = _validate_permissions(
        cls, permissions if permissions is not None else ["read"]
    )
    if cls.spec.requires_credentials and not secrets:
        raise InvalidReferenceError(f"{cls.spec.display_name} requires credentials.")
    if secrets and not cls.spec.requires_credentials:
        raise InvalidReferenceError(f"{cls.spec.display_name} does not accept credentials.")

    with ops.SessionLocal() as session:
        with session.begin():
            ensure_workspace(session, workspace_id)
            conn = _get_connection(session, workspace_id, provider)
            if conn is not None and conn.status == "connected":
                raise ConflictError(f"{cls.spec.display_name} is already connected.")
            if conn is None:
                conn = IntegrationConnection(workspace_id=workspace_id, provider=provider)
                session.add(conn)

            if conn.credential_ref:
                credentials.remove(session, workspace_id, conn.credential_ref)
                conn.credential_ref = None
            if secrets:
                conn.credential_ref = credentials.put(session, workspace_id, secrets)

            conn.permissions = json.dumps(permissions)
            conn.config = json.dumps(config or {})
            session.flush()

            try:
                outcome = build_connector(session, workspace_id, conn).connect()
                ok, error = outcome.ok, outcome.error
            except Exception as exc:  # connector bugs must not leak secrets
                logger.exception("Connector %s failed to connect", provider)
                ok, error = False, f"Connection failed ({type(exc).__name__})."

            conn.status = "connected" if ok else "error"
            conn.last_error = None if ok else (error or "Connection failed.")
            conn.connected_at = _now() if ok else None

            audit.record(session, "integration", conn.id,
                         "integration.connected" if ok else "integration.connect_failed",
                         {"provider": provider, "permissions": permissions, "error": conn.last_error})

        return get_integration(workspace_id, provider)


def disconnect(workspace_id: int, provider: str) -> dict:
    cls = _connector_cls(provider)
    with ops.SessionLocal() as session:
        with session.begin():
            conn = _get_connection(session, workspace_id, provider)
            if conn is None or conn.status == "disconnected":
                raise ConflictError(f"{cls.spec.display_name} is not connected.")
            try:
                build_connector(session, workspace_id, conn).disconnect()
            except Exception:
                logger.exception("Connector %s failed during disconnect", provider)
            if conn.credential_ref:
                credentials.remove(session, workspace_id, conn.credential_ref)
                conn.credential_ref = None
            conn.status = "disconnected"
            conn.last_error = None
            audit.record(session, "integration", conn.id, "integration.disconnected",
                         {"provider": provider})
        return get_integration(workspace_id, provider)


def update_permissions(workspace_id: int, provider: str, permissions) -> dict:
    cls = _connector_cls(provider)
    permissions = _validate_permissions(cls, permissions)
    with ops.SessionLocal() as session:
        with session.begin():
            conn = _get_connection(session, workspace_id, provider)
            if conn is None or conn.status == "disconnected":
                raise ConflictError(f"{cls.spec.display_name} is not connected.")
            previous = json.loads(conn.permissions)
            if previous != permissions:
                conn.permissions = json.dumps(permissions)
                audit.record(session, "integration", conn.id, "integration.permissions_changed",
                             {"provider": provider, "from": previous, "to": permissions})
        return get_integration(workspace_id, provider)


def sync(workspace_id: int, provider: str) -> dict:
    cls = _connector_cls(provider)
    if not cls.spec.supports_sync:
        raise InvalidReferenceError(f"{cls.spec.display_name} does not support sync.")

    with ops.SessionLocal() as session:
        with session.begin():
            conn = require_permission(session, workspace_id, provider, "read")
            run = IntegrationSyncRun(connection_id=conn.id, status="running", started_at=_now())
            session.add(run)
            try:
                outcome = build_connector(session, workspace_id, conn).sync()
                ok, count, error = outcome.ok, outcome.records_synced, outcome.error
            except UnsupportedOperation as exc:
                ok, count, error = False, 0, str(exc)
            except Exception as exc:
                logger.exception("Sync failed for %s", provider)
                ok, count, error = False, 0, f"Sync failed ({type(exc).__name__})."

            run.status = "success" if ok else "failed"
            run.records_synced = count if ok else 0
            run.error = None if ok else (error or "Sync failed.")
            run.finished_at = _now()
            conn.last_sync_status = run.status
            conn.last_error = run.error
            if ok:
                conn.last_sync_at = run.finished_at
        return get_integration(workspace_id, provider)


def require_permission(session, workspace_id: int, provider: str, permission: str) -> IntegrationConnection:
    """Raise PermissionDeniedError unless connected with `permission` granted."""
    conn = _get_connection(session, workspace_id, provider)
    if conn is None or conn.status != "connected":
        raise PermissionDeniedError(f"Integration '{provider}' is not connected in this workspace.")
    if permission not in json.loads(conn.permissions or "[]"):
        raise PermissionDeniedError(f"Integration '{provider}' has not been granted '{permission}' permission.")
    return conn
