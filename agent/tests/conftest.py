import pytest


@pytest.fixture(autouse=True)
def test_database(tmp_path, monkeypatch):
    """Point every agent test at its own database, never the dev one."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
