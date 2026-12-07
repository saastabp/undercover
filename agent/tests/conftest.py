import pytest
from fastapi.testclient import TestClient

from agent import main
from backend.main import app


@pytest.fixture(autouse=True)
def test_database(tmp_path, monkeypatch):
    """Point every agent test at its own database, never the dev one."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))


@pytest.fixture(autouse=True)
def backend(test_database, monkeypatch):
    """Send the agent's backend calls to the app in-process, and retry at once."""
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(main, "TOOL_RETRY_DELAY", 0)
