"""Action (tool) registry.

An action is the only way an agent or the owner can make a connector do
something. Each definition names the integration + operation it needs; the
permission required is taken from the connector's declared operation, so an
action cannot claim a weaker permission than the operation needs.
"""
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel

from integrations import registry as connectors
from integrations.base import BaseConnector
from integrations.models import OperationResult


def default_execute(connector: BaseConnector, kind: str, operation: str,
                    params: BaseModel, idempotency_key: str) -> OperationResult:
    data = params.model_dump()
    if kind == "read":
        return connector.read(operation, data)
    return connector.write(operation, data, idempotency_key)


@dataclass(frozen=True)
class ActionDefinition:
    name: str
    description: str
    input_model: type[BaseModel]
    provider: str
    operation: str
    requires_approval: bool = True
    execute: Callable[..., OperationResult] = default_execute
    # Agent autonomy (see actions/policy.py). Conservative by default: agents
    # need owner approval, and owners cannot make an action autonomous unless
    # the definition explicitly allows it.
    default_agent_mode: str = "approval_required"
    autonomy_allowed: bool = False
    # Optional hook run in the same transaction that marks the action
    # completed: on_success(session, action_row, result_dict).
    on_success: Callable[..., None] | None = None

    @property
    def permission(self) -> str:
        connector = connectors.get(self.provider)
        op = connector.spec.operation(self.operation) if connector else None
        if op is None:
            raise ValueError(f"{self.provider} has no operation '{self.operation}'.")
        return op.kind

    def input_schema(self) -> dict:
        return self.input_model.model_json_schema()


_ACTIONS: dict[str, ActionDefinition] = {}


def register(action: ActionDefinition) -> ActionDefinition:
    if action.name in _ACTIONS and _ACTIONS[action.name] is not action:
        raise ValueError(f"Action '{action.name}' is already registered.")
    # Fail fast on definitions that reference unknown operations.
    connector = connectors._CONNECTORS.get(action.provider)
    if connector is not None and connector.spec.operation(action.operation) is None:
        raise ValueError(f"{action.provider} has no operation '{action.operation}'.")
    if connector is not None and connector.spec.operation(action.operation).kind == "write" \
            and not action.requires_approval:
        raise ValueError("Write actions must require owner approval.")
    if action.default_agent_mode not in ("autonomous", "approval_required", "restricted"):
        raise ValueError(f"Invalid default_agent_mode '{action.default_agent_mode}'.")
    if action.default_agent_mode == "autonomous":
        if not action.autonomy_allowed:
            raise ValueError("default_agent_mode='autonomous' requires autonomy_allowed=True.")
        if connector is not None and connector.spec.operation(action.operation).kind == "write":
            raise ValueError("Write actions cannot be autonomous by default; the owner must opt in.")
    _ACTIONS[action.name] = action
    return action


def unregister(name: str) -> None:
    _ACTIONS.pop(name, None)


def get(name: str) -> ActionDefinition | None:
    connectors.load_builtin_connectors()
    return _ACTIONS.get(name)


def all_actions() -> list[ActionDefinition]:
    connectors.load_builtin_connectors()
    return sorted(_ACTIONS.values(), key=lambda a: a.name)
