"""Test helpers: temporary SQLite database and Gemini-free imports.

Not a test module itself. Nothing here touches data/business.db.
"""
import os
import sys
import tempfile
import types
from unittest import mock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import database.operations as ops
from database.connection import Base
import database.models  # noqa: F401  (register tables)


def install_fake_agent_memory():
    """Make `agent.memory` importable without constructing a Gemini client.

    agent.customer_memory imports `llm` from agent.memory at import time.
    Any accidental LLM use raises immediately.
    """
    if "agent.memory" in sys.modules and getattr(
        sys.modules["agent.memory"], "_is_fake", False
    ):
        return

    def _forbidden(*args, **kwargs):
        raise AssertionError("Gemini must not be called in unit tests.")

    fake_llm = mock.MagicMock()
    fake_llm.invoke.side_effect = _forbidden
    fake_llm.with_structured_output.return_value.invoke.side_effect = _forbidden

    fake = types.ModuleType("agent.memory")
    fake._is_fake = True
    fake.llm = fake_llm
    fake.generate_summary = _forbidden
    sys.modules["agent.memory"] = fake
    sys.modules.pop("agent.customer_memory", None)


class TempDatabase:
    """Temp SQLite DB patched into database.operations.SessionLocal."""

    def start(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.engine = create_engine(f"sqlite:///{self.path}")

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        session_factory = sessionmaker(bind=self.engine, autoflush=False)
        self.patcher = mock.patch.object(ops, "SessionLocal", session_factory)
        self.patcher.start()
        return self

    def stop(self):
        self.patcher.stop()
        self.engine.dispose()
        os.remove(self.path)
