"""Agent autonomy policies (server-side).

Applies only to actions initiated by an agent (initiated_by != "owner"):

* autonomous         - the agent may execute without owner approval
                       (only for definitions with autonomy_allowed=True).
* approval_required  - the owner must approve before execution (default).
* restricted         - the agent may not run the action at all.

A workspace row overrides the definition's default_agent_mode. Integration
permissions are still checked before every execution regardless of mode.
"""
from sqlalchemy import select

from actions import registry
from database import operations as ops
from database.models import ActionPolicy
from services import audit
from services.errors import InvalidReferenceError

MODES = ("autonomous", "approval_required", "restricted")


def is_agent(initiated_by: str | None) -> bool:
    return (initiated_by or audit.OWNER) != audit.OWNER


def _row(session, workspace_id, action_name):
    return session.scalar(select(ActionPolicy).where(
        ActionPolicy.workspace_id == workspace_id,
        ActionPolicy.action_name == action_name,
    ))


def effective_mode(session, workspace_id: int, definition) -> str:
    row = _row(session, workspace_id, definition.name)
    mode = row.mode if row else definition.default_agent_mode
    if mode not in MODES:
        return "restricted"
    if mode == "autonomous" and not definition.autonomy_allowed:
        return "approval_required"  # defensive: never escalate beyond the definition
    return mode


def _view(definition, mode, is_default):
    return {
        "action_name": definition.name,
        "description": definition.description,
        "provider": definition.provider,
        "permission": definition.permission,
        "mode": mode,
        "default_mode": definition.default_agent_mode,
        "is_default": is_default,
        "autonomy_allowed": definition.autonomy_allowed,
        "allowed_modes": [m for m in MODES if m != "autonomous" or definition.autonomy_allowed],
    }


def list_policies(workspace_id: int) -> list[dict]:
    with ops.SessionLocal() as session:
        return [
            _view(d, effective_mode(session, workspace_id, d), _row(session, workspace_id, d.name) is None)
            for d in registry.all_actions()
        ]


def set_policy(workspace_id: int, action_name: str, mode: str) -> dict:
    from integrations.manager import ensure_workspace

    definition = registry.get(action_name)
    if definition is None:
        raise InvalidReferenceError(f"Unknown action '{action_name}'.")
    if mode not in MODES:
        raise InvalidReferenceError(f"Unknown mode '{mode}'; allowed: {list(MODES)}.")
    if mode == "autonomous" and not definition.autonomy_allowed:
        raise InvalidReferenceError(f"{action_name} cannot be made autonomous.")

    with ops.SessionLocal() as session:
        with session.begin():
            ensure_workspace(session, workspace_id)
            row = _row(session, workspace_id, action_name)
            previous = row.mode if row else definition.default_agent_mode
            if row is None:
                row = ActionPolicy(workspace_id=workspace_id, action_name=action_name, mode=mode)
                session.add(row)
            row.mode = mode
            session.flush()
            if previous != mode:
                audit.record(session, "action_policy", row.id, "policy.changed",
                             {"action_name": action_name, "from": previous, "to": mode})
            return _view(definition, mode, False)
