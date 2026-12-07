import re

from agent.api import (
    BACKEND_TIMEOUT,
    DEFAULT_API_URL,
    Api,
    new_id,
    segment,
    waiting_claims,
)
from agent.api import backend as real_backend
from agent.tests.stubs import SEEDED_CLAIMS, api

# conftest.py sends the agent's calls to the app in-process; this is the real client.


def test_the_backend_client_uses_the_url_in_the_environment(monkeypatch):
    monkeypatch.setenv("UNDERCOVER_API_URL", "http://backend.test:8001")
    with real_backend() as client:
        assert str(client.base_url) == "http://backend.test:8001"
        assert client.timeout.read == BACKEND_TIMEOUT


def test_the_backend_client_defaults_to_the_local_backend(monkeypatch):
    monkeypatch.delenv("UNDERCOVER_API_URL", raising=False)
    with real_backend() as client:
        assert str(client.base_url) == DEFAULT_API_URL


def test_each_call_carries_a_request_id_from_the_runs_trace_id():
    calls = Api("run-1")
    first = calls.call("GET", "/api/claims")
    second = calls.call("GET", "/api/claims")
    assert first.headers["X-Request-ID"] == "run-1-1"
    assert second.headers["X-Request-ID"] == "run-1-2"


def test_a_new_id_is_its_prefix_and_eight_hex_digits():
    assert re.fullmatch(r"run-[0-9a-f]{8}", new_id("run"))
    assert re.fullmatch(r"CLM-1001-[0-9a-f]{8}", new_id("CLM-1001"))
    assert new_id("run") != new_id("run")


def test_a_segment_cannot_reach_another_path():
    assert segment("CLM-1001/sign-off?x=1") == "CLM-1001%2Fsign-off%3Fx%3D1"


def test_the_waiting_claims_are_the_queue_without_the_others():
    api("POST", "/api/claims/CLM-1001/start")
    waiting = waiting_claims(Api("queue-1"))
    assert len(waiting) == SEEDED_CLAIMS - 1
    assert "CLM-1001" not in [claim["claim_id"] for claim in waiting]
    assert {claim["status"] for claim in waiting} == {"waiting"}
