"""Connector registry: provider name -> connector class."""
from integrations.base import BaseConnector

_CONNECTORS: dict[str, type[BaseConnector]] = {}


def register(connector_cls: type[BaseConnector]) -> type[BaseConnector]:
    provider = connector_cls.spec.provider
    existing = _CONNECTORS.get(provider)
    if existing is not None and existing is not connector_cls:
        raise ValueError(f"Connector '{provider}' is already registered.")
    _CONNECTORS[provider] = connector_cls
    return connector_cls


def unregister(provider: str) -> None:
    _CONNECTORS.pop(provider, None)


def get(provider: str) -> type[BaseConnector] | None:
    load_builtin_connectors()
    return _CONNECTORS.get(provider)


def all_connectors() -> list[type[BaseConnector]]:
    load_builtin_connectors()
    return sorted(_CONNECTORS.values(), key=lambda c: c.spec.display_name)


_loaded = False


def load_builtin_connectors() -> None:
    """Import built-in connector packages (each registers itself)."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    import integrations.connectors.mock  # noqa: F401
