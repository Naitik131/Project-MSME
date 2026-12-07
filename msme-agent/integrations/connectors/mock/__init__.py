"""Mock connector package. Importing registers the connector and its actions."""
from integrations.connectors.mock import actions  # noqa: F401
from integrations.connectors.mock.connector import (  # noqa: F401
    MockConnector,
    inject_failures,
    reset_mock_state,
)
