import logging
import sqlite3
from contextlib import closing

import pytest

from backend import db, reset, routes
from backend.documents import INSTRUCTIONS

SEED_FILES = [
    "claims.json",
    "company.json",
    "customers.json",
    "handlers.json",
    "plans.json",
    "policies.json",
]


def claim_status(claim_id):
    with closing(db.connect()) as conn:
        row = conn.execute("SELECT status FROM claims WHERE claim_id = ?", (claim_id,))
        return row.fetchone()["status"]


def set_status(claim_id, status):
    with closing(db.connect()) as conn, conn:
        conn.execute(
            "UPDATE claims SET status = ? WHERE claim_id = ?", (status, claim_id)
        )


@pytest.fixture
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))


@pytest.mark.usefixtures("fresh_db")
def test_seed_loads_only_the_six_seed_files(monkeypatch):
    loaded = []
    load_json = db.load_json

    def spy(name):
        loaded.append(name)
        return load_json(name)

    monkeypatch.setattr(db, "load_json", spy)
    db.init_db()
    assert sorted(loaded) == SEED_FILES


@pytest.mark.usefixtures("fresh_db")
def test_init_db_seeds_only_an_empty_database():
    db.init_db()
    set_status("CLM-1001", "decided")
    db.init_db()
    assert claim_status("CLM-1001") == "decided"


@pytest.mark.usefixtures("fresh_db")
def test_reset_seeds_again_and_reports(capsys):
    db.init_db()
    set_status("CLM-1001", "decided")
    reset.main()
    assert capsys.readouterr().out.startswith(
        "Seeded 25 claims, 50 policies, 49 customers and 3 handlers into "
    )
    assert claim_status("CLM-1001") == "waiting"


def test_money_is_converted_exactly():
    assert db.cents(1000.01) == 100001
    assert db.cents(420) == 42000
    assert db.dollars(125000) == 1250.0


def test_list_claims_is_the_queue_oldest_first(client):
    claims = client.get("/api/claims").json()
    ids = [claim["claim_id"] for claim in claims]
    dates = [claim["submitted_on"] for claim in claims]
    assert len(claims) == 25
    assert ids[:3] == ["CLM-1001", "CLM-1008", "CLM-1011"]
    assert ids[-2:] == ["CLM-1006", "CLM-1020"]
    assert dates == sorted(dates)
    assert {claim["status"] for claim in claims} == {"waiting"}
    assert claims[0] == {
        "claim_id": "CLM-1001",
        "submitted_on": "2026-06-24",
        "customer_name": "Maya Patel",
        "claim_type": "trip_delay",
        "amount_claimed": 420.0,
        "status": "waiting",
        "decision": None,
        "payout": None,
        "payment": None,
    }


def test_get_claim_in_full(client):
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["customer_name"] == "Maya Patel"
    assert claim["policy_id"] == "POL-2001"
    assert claim["customer_id"] == "CUS-3001"
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["amount_claimed"] == 420.0
    assert claim["status"] == "waiting"
    assert claim["decision"] is None
    assert claim["sign_off"] is None
    assert claim["payment"] is None
    assert claim["payment_state"] is None
    assert claim["failed_runs"] == []


@pytest.mark.parametrize(
    ("path", "detail"),
    [
        ("/api/claims/CLM-9999", "Claim CLM-9999 not found"),
        ("/api/policies/POL-9999", "Policy POL-9999 not found"),
        ("/api/customers/CUS-9999/history", "Customer CUS-9999 not found"),
        ("/api/nothing-here", "Not Found"),
    ],
)
def test_unknown_records_are_404(client, path, detail):
    response = client.get(path)
    assert response.status_code == 404
    assert response.json() == {"detail": detail}


def test_sql_in_a_claim_id_is_only_an_unknown_id(client):
    claim_id = "CLM-1001' OR '1'='1"
    response = client.get(f"/api/claims/{claim_id}")
    assert response.status_code == 404
    assert response.json() == {"detail": f"Claim {claim_id} not found"}


def test_get_policy_with_its_plan_limits(client):
    policy = client.get("/api/policies/POL-2001").json()
    assert policy["plan"] == "premium"
    assert policy["plan_limits"]["trip_delay_max"] == 800
    assert policy["plan_limits"]["deductible"] == 50
    assert policy["add_on_details"] == []
    assert policy["deductible_applies_to"] == ["baggage", "emergency_medical"]


def test_get_policy_with_an_add_on(client):
    policy = client.get("/api/policies/POL-2009").json()
    assert [a["add_on"] for a in policy["add_on_details"]] == ["electronics_plus"]
    assert policy["add_on_details"][0]["electronics_per_item_limit"] == 1200


def test_an_add_on_without_an_electronics_limit_has_null(client):
    policy = client.get("/api/policies/POL-2111").json()
    assert policy["add_on_details"] == [
        {
            "add_on": "adventure_sports",
            "name": "Adventure Sports",
            "effect": "Covers injuries from the adventure sports listed in the "
            "policy wording.",
            "electronics_per_item_limit": None,
        }
    ]


def test_claim_history_has_no_personal_details(client):
    response = client.get("/api/customers/CUS-3001/history")
    history = response.json()
    assert set(history) == {"customer_id", "previous_claims"}
    assert [claim["claim_id"] for claim in history["previous_claims"]] == ["CLM-0412"]
    for detail in ("maya.patel@example.com", "555 0143", "Wayne Street", "1988-03-14"):
        assert detail not in response.text


def test_the_policy_wording_is_no_longer_served_whole(client):
    assert client.get("/api/policy-wording").status_code == 404


def test_both_sets_of_instructions_are_served_from_their_files(client):
    assert client.get("/api/instructions").json() == {
        "queue": (INSTRUCTIONS / "queue.md").read_text(),
        "claim": (INSTRUCTIONS / "claim.md").read_text(),
    }


def test_list_handlers(client):
    handlers = client.get("/api/handlers").json()
    assert [handler["handler_id"] for handler in handlers] == [
        "HND-01",
        "HND-02",
        "HND-03",
    ]
    assert handlers[0] == {
        "handler_id": "HND-01",
        "name": "Dana Whitfield",
        "role": "Senior Claims Handler",
        "can_approve_over_limit": True,
    }


def test_every_operation_has_an_id_a_one_line_docstring_and_no_optional_inputs(
    client,
):
    spec = client.get("/openapi.json").json()
    schemas = spec.get("components", {}).get("schemas", {})
    for methods in spec["paths"].values():
        for operation in methods.values():
            assert operation["operationId"]
            assert operation["summary"]
            assert "\n" not in operation["description"].strip()
            parameters = operation.get("parameters", [])
            assert all(parameter["required"] for parameter in parameters)
            body = operation.get("requestBody")
            if body:
                assert body["required"]
                ref = body["content"]["application/json"]["schema"]["$ref"]
                schema = schemas[ref.rsplit("/", 1)[-1]]
                assert set(schema["required"]) == set(schema["properties"])


def test_requests_are_logged_on_entry_and_exit(client, caplog):
    caplog.set_level(logging.INFO, logger="undercover.backend")
    response = client.get("/api/claims/CLM-1001", headers={"X-Request-ID": "req-1"})
    logged = [r for r in caplog.records if r.name == "undercover.backend"]
    messages = [record.getMessage() for record in logged]
    assert response.headers["X-Request-ID"] == "req-1"
    assert {record.request_id for record in logged} == {"req-1"}
    assert (
        "request.start operation=get_claim method=GET params={'claim_id': 'CLM-1001'}"
    ) in messages
    assert any(
        message.startswith("request.end operation=get_claim status=200 duration_ms=")
        for message in messages
    )


def test_a_request_id_is_generated_when_none_is_sent(client):
    assert len(client.get("/api/health").headers["X-Request-ID"]) == 32


def test_error_responses_are_logged_at_error_level(client, caplog):
    client.get("/api/claims/CLM-9999", headers={"X-Request-ID": "req-2"})
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [error.getMessage() for error in errors] == [
        'request.error status=404 body={"detail":"Claim CLM-9999 not found"}'
    ]
    assert errors[0].request_id == "req-2"
    assert errors[0].exc_info is not None


def test_an_unhandled_error_is_logged_and_answered_with_a_500(
    client, caplog, monkeypatch
):
    def broken():
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(routes, "connect", broken)
    response = client.get("/api/claims", headers={"X-Request-ID": "req-3"})
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert len(errors) == 1
    assert "operation=list_claims status=500" in errors[0].getMessage()
    assert errors[0].request_id == "req-3"
    assert errors[0].exc_info is not None
