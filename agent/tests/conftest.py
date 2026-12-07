import pytest
from fastapi.testclient import TestClient

from agent import __main__ as cli
from agent import api as agent_api
from backend.main import app


@pytest.fixture(autouse=True)
def test_database(tmp_path, monkeypatch):
    """Point every agent test at its own database, never the dev one."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))


@pytest.fixture(autouse=True)
def backend(test_database, monkeypatch):
    """Send the agent's backend calls to the app in-process, and retry at once."""
    monkeypatch.setattr(agent_api, "backend", lambda: TestClient(app))
    monkeypatch.setattr(agent_api, "TOOL_RETRY_DELAY", 0)


@pytest.fixture(autouse=True)
def no_env_file(monkeypatch):
    """Keep the command line from loading the developer's .env into the tests."""
    monkeypatch.setattr(cli, "load_dotenv", lambda **kwargs: False)
