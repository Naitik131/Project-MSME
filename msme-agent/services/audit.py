"""Audit trail for owner actions.

`record()` is always called inside the caller's transaction, so an
action and its audit entry are committed (or rolled back) together.
"""
import json

from sqlalchemy import select

from database import operations as ops
from database.models import AuditLog

OWNER = "owner"


def record(session, entity_type, entity_id, action, details=None, actor=OWNER):
    entry = AuditLog(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        details=json.dumps(details or {}, default=str, sort_keys=True),
    )
    session.add(entry)
    return entry


def _to_dict(entry):
    return {
        "id": entry.id,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "action": entry.action,
        "actor": entry.actor,
        "details": json.loads(entry.details or "{}"),
        "created_at": entry.created_at,
    }


def list_audit(entity_type=None, entity_id=None, limit=100):
    with ops.SessionLocal() as session:
        query = select(AuditLog)
        if entity_type:
            query = query.where(AuditLog.entity_type == entity_type)
        if entity_id is not None:
            query = query.where(AuditLog.entity_id == entity_id)
        rows = session.scalars(
            query.order_by(AuditLog.id.desc()).limit(limit)
        ).all()
        return [_to_dict(r) for r in rows]
