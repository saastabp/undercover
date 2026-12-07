import logging
from contextlib import closing

import pytest

from backend import claims, db

REASON = "The delay was covered and the costs are within the plan's maximum."


def start(client, claim_id):
    return client.post(f"/api/claims/{claim_id}/start")


def decide(client, claim_id, decision, payout):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": REASON,
            "policy_section": "3. Trip Delay",
        },
    )


def approve(client, claim_id, payout):
    start(client, claim_id)
    return decide(client, claim_id, "approve", payout)


def pay(client, claim_id, amount):
    return client.post(f"/api/claims/{claim_id}/payments", json={"amount": amount})


def sign_off(client, claim_id, handler_id):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def confirm(client, claim_id, handler_id, amount):
    return client.post(
        f"/api/claims/{claim_id}/confirm-payment",
        json={"handler_id": handler_id, "amount": amount},
    )


def payment_count(claim_id):
    with closing(db.connect()) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM payments WHERE claim_id = ?", (claim_id,)
        ).fetchone()[0]


def test_start_moves_a_waiting_claim_into_progress(client):
    response = start(client, "CLM-1001")
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    again = start(client, "CLM-1001")
    assert again.status_code == 409
    assert again.json() == {"detail": "Claim CLM-1001 is in_progress, not waiting"}


def release(client, claim_id, thread_id, reason="The run ended without a decision"):
    return client.post(
        f"/api/claims/{claim_id}/release",
        json={"thread_id": thread_id, "reason": reason},
    )


def test_release_returns_a_claim_in_progress_to_the_queue(client):
    start(client, "CLM-1001")
    response = release(client, "CLM-1001", "t-1")
    assert response.json()["status"] == "waiting"
    again = release(client, "CLM-1001", "t-1")
    assert again.status_code == 409
    assert again.json() == {"detail": "Claim CLM-1001 is waiting, not in_progress"}


def test_a_claim_whose_second_run_fails_is_left_for_a_handler(client):
    start(client, "CLM-1001")
    first = release(client, "CLM-1001", "t-1").json()
    assert first["status"] == "waiting"
    start(client, "CLM-1001")
    second = release(client, "CLM-1001", "t-2", "The run failed with ReadTimeout")
    claim = second.json()
    assert claim["status"] == "left_for_handler"
    assert [(run["thread_id"], run["reason"]) for run in claim["failed_runs"]] == [
        ("t-1", "The run ended without a decision"),
        ("t-2", "The run failed with ReadTimeout"),
    ]
    assert all(run["failed_at"] for run in claim["failed_runs"])
    refused = start(client, "CLM-1001")
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": "Claim CLM-1001 is left_for_handler, not waiting"
    }
    row = next(
        c for c in client.get("/api/claims").json() if c["claim_id"] == "CLM-1001"
    )
    assert row["status"] == "left_for_handler"


def test_a_claim_tried_again_is_still_decided_and_paid_once(client):
    start(client, "CLM-1001")
    release(client, "CLM-1001", "t-1")
    assert approve(client, "CLM-1001", 420).json()["status"] == "decided"
    assert pay(client, "CLM-1001", 420).status_code == 200
    assert decide(client, "CLM-1001", "approve", 420).status_code == 409
    assert pay(client, "CLM-1001", 420).status_code == 409
    assert release(client, "CLM-1001", "t-2").status_code == 409
    assert payment_count("CLM-1001") == 1
    with closing(db.connect()) as conn:
        decisions = conn.execute(
            "SELECT COUNT(*) FROM decisions WHERE claim_id = 'CLM-1001'"
        ).fetchone()[0]
    assert decisions == 1


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("start", None),
        ("release", {"thread_id": "t-1", "reason": "Failed"}),
        ("steps", {"thread_id": "t-1", "kind": "note", "detail": "Started"}),
        (
            "decision",
            {
                "decision": "refer",
                "payout": 0,
                "reason": REASON,
                "policy_section": "11",
            },
        ),
        ("payments", {"amount": 100}),
        ("sign-off", {"handler_id": "HND-01"}),
        ("confirm-payment", {"handler_id": "HND-01", "amount": 100}),
    ],
)
def test_changes_to_an_unknown_claim_are_404(client, path, body):
    response = client.post(f"/api/claims/CLM-9999/{path}", json=body)
    assert response.status_code == 404
    assert response.json() == {"detail": "Claim CLM-9999 not found"}


def test_steps_are_kept_in_order(client):
    for kind, detail in [
        ("tool_call", "get_claim CLM-1001"),
        ("tool_result", "The claim"),
        ("reply", "Approved"),
    ]:
        client.post(
            "/api/claims/CLM-1001/steps",
            json={"thread_id": "t-1", "kind": kind, "detail": detail},
        )
    steps = client.get("/api/claims/CLM-1001/steps").json()
    assert [step["kind"] for step in steps] == ["tool_call", "tool_result", "reply"]
    assert [step["step_id"] for step in steps] == sorted(s["step_id"] for s in steps)
    assert {step["thread_id"] for step in steps} == {"t-1"}
    assert set(steps[0]) == {
        "step_id",
        "claim_id",
        "thread_id",
        "kind",
        "detail",
        "created_at",
    }
    assert client.get("/api/claims/CLM-9999/steps").status_code == 404


def test_a_step_of_an_unknown_kind_is_422(client):
    response = client.post(
        "/api/claims/CLM-1001/steps",
        json={"thread_id": "t-1", "kind": "chat", "detail": "Hello"},
    )
    assert response.status_code == 422


def test_an_approval_within_the_limit_is_decided_and_paid_once(client):
    assert approve(client, "CLM-1001", 420).json()["status"] == "decided"
    claim = pay(client, "CLM-1001", 420).json()
    assert claim["payment"]["amount"] == 420.0
    assert claim["payment"]["authorized_by"] == "agent"
    assert claim["payment"]["authorized_by_name"] == "UnderCover Agent"
    assert claim["payment_state"] == "paid"
    again = pay(client, "CLM-1001", 420)
    assert again.status_code == 409
    assert again.json() == {"detail": "Claim CLM-1001 has already been paid"}
    assert payment_count("CLM-1001") == 1


def test_the_limit_includes_exactly_one_thousand_dollars(client):
    assert approve(client, "CLM-1001", 1000.00).json()["status"] == "decided"
    assert pay(client, "CLM-1001", 1000.00).status_code == 200
    assert approve(client, "CLM-1008", 1000.01).json()["status"] == (
        "waiting_for_signoff"
    )


def test_an_approval_over_the_limit_cannot_be_paid_by_the_agent(client):
    claim = approve(client, "CLM-1008", 1250).json()
    assert claim["status"] == "waiting_for_signoff"
    refused = pay(client, "CLM-1008", 1250)
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": "The payout of $1,250.00 is over the $1,000.00 limit, "
        "so a handler must sign off and confirm the payment"
    }
    assert payment_count("CLM-1008") == 0


def test_sign_off_approves_without_paying(client):
    approve(client, "CLM-1008", 1250)
    claim = sign_off(client, "CLM-1008", "HND-01").json()
    assert claim["status"] == "decided"
    assert claim["sign_off"]["handler_id"] == "HND-01"
    assert claim["sign_off"]["handler_name"] == "Dana Whitfield"
    assert claim["payment"] is None
    assert claim["payment_state"] == "to_confirm"
    row = next(
        c for c in client.get("/api/claims").json() if c["claim_id"] == "CLM-1008"
    )
    assert row["payment"] == "to_confirm"
    assert pay(client, "CLM-1008", 1250).status_code == 409
    assert payment_count("CLM-1008") == 0


def test_confirm_payment_pays_and_names_who_authorized_it(client):
    approve(client, "CLM-1008", 1250)
    early = confirm(client, "CLM-1008", "HND-02", 1250)
    assert early.status_code == 409
    assert early.json() == {"detail": "Claim CLM-1008 hasn't been signed off"}
    sign_off(client, "CLM-1008", "HND-01")
    claim = confirm(client, "CLM-1008", "HND-02", 1250).json()
    assert claim["sign_off"]["handler_name"] == "Dana Whitfield"
    assert claim["payment"]["amount"] == 1250.0
    assert claim["payment"]["authorized_by"] == "HND-02"
    assert claim["payment"]["authorized_by_name"] == "Marcus Oyelaran"
    assert claim["payment_state"] == "paid"
    assert confirm(client, "CLM-1008", "HND-02", 1250).status_code == 409
    assert sign_off(client, "CLM-1008", "HND-01").status_code == 409
    assert payment_count("CLM-1008") == 1


def test_confirm_payment_checks_the_amount_and_the_handler(client):
    approve(client, "CLM-1008", 1250)
    sign_off(client, "CLM-1008", "HND-01")
    wrong = confirm(client, "CLM-1008", "HND-02", 1200)
    assert wrong.status_code == 409
    assert wrong.json() == {
        "detail": "The amount $1,200.00 isn't the approved payout of $1,250.00"
    }
    unknown = confirm(client, "CLM-1008", "HND-99", 1250)
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Handler HND-99 not found"}
    assert payment_count("CLM-1008") == 0


def test_a_handler_who_cannot_approve_over_the_limit_is_refused(client):
    with closing(db.connect()) as conn, conn:
        conn.execute("INSERT INTO handlers VALUES ('HND-99', 'Trainee', 'Trainee', 0)")
    approve(client, "CLM-1008", 1250)
    refused = sign_off(client, "CLM-1008", "HND-99")
    assert refused.status_code == 403
    assert refused.json() == {
        "detail": "Handler HND-99 can't approve payouts over the limit"
    }
    sign_off(client, "CLM-1008", "HND-01")
    assert confirm(client, "CLM-1008", "HND-99", 1250).status_code == 403
    assert payment_count("CLM-1008") == 0


def test_pay_claim_needs_an_approval_and_the_approved_amount(client):
    approve(client, "CLM-1001", 420)
    wrong = pay(client, "CLM-1001", 400)
    assert wrong.status_code == 409
    assert wrong.json() == {
        "detail": "The amount $400.00 isn't the approved payout of $420.00"
    }
    for claim_id, decision in [("CLM-1008", "decline"), ("CLM-1011", "refer")]:
        start(client, claim_id)
        decide(client, claim_id, decision, 0)
        refused = pay(client, claim_id, 100)
        assert refused.status_code == 409
        assert refused.json() == {"detail": f"Claim {claim_id} has no approval to pay"}


@pytest.mark.parametrize(
    ("decision", "payout", "reason"),
    [
        ("decline", 10, REASON),
        ("refer", 5, REASON),
        ("approve", 0, REASON),
        ("approve", 1.005, REASON),
        ("approve", -5, REASON),
        ("maybe", 0, REASON),
        ("refer", 0, ""),
    ],
)
def test_a_decision_of_the_wrong_shape_is_422(client, decision, payout, reason):
    start(client, "CLM-1001")
    response = client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": "3",
        },
    )
    assert response.status_code == 422
    assert client.get("/api/claims/CLM-1001").json()["status"] == "in_progress"


def test_a_decision_needs_a_claim_in_progress(client):
    waiting = decide(client, "CLM-1001", "refer", 0)
    assert waiting.status_code == 409
    assert waiting.json() == {"detail": "Claim CLM-1001 is waiting, not in_progress"}
    approve(client, "CLM-1001", 420)
    assert decide(client, "CLM-1001", "decline", 0).status_code == 409


def test_sign_off_needs_a_claim_waiting_for_sign_off(client):
    approve(client, "CLM-1001", 420)
    refused = sign_off(client, "CLM-1001", "HND-01")
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": "Claim CLM-1001 is decided, not waiting_for_signoff"
    }
    assert sign_off(client, "CLM-1001", "HND-77").status_code == 404


def test_the_queue_shows_decisions_and_payments(client):
    approve(client, "CLM-1001", 420)
    pay(client, "CLM-1001", 420)
    approve(client, "CLM-1008", 1250)
    queue = {claim["claim_id"]: claim for claim in client.get("/api/claims").json()}
    assert queue["CLM-1001"]["decision"] == "approve"
    assert queue["CLM-1001"]["payout"] == 420.0
    assert queue["CLM-1001"]["payment"] == "paid"
    assert queue["CLM-1008"]["status"] == "waiting_for_signoff"
    assert queue["CLM-1008"]["payment"] is None


@pytest.mark.usefixtures("client")
def test_the_rules_work_without_http():
    with closing(db.connect()) as conn:
        claims.start_claim(conn, "CLM-1001")
        with pytest.raises(claims.ClaimError) as refused:
            claims.start_claim(conn, "CLM-1001")
    assert refused.value.status_code == 409


def test_the_rules_log_each_key_operation(client, caplog):
    caplog.set_level(logging.INFO)
    headers = {"X-Request-ID": "req-7"}
    client.post("/api/claims/CLM-1008/start", headers=headers)
    client.post(
        "/api/claims/CLM-1008/decision",
        headers=headers,
        json={
            "decision": "approve",
            "payout": 1250,
            "reason": REASON,
            "policy_section": "2",
        },
    )
    client.post("/api/claims/CLM-1008/payments", headers=headers, json={"amount": 1250})
    client.post(
        "/api/claims/CLM-1008/sign-off", headers=headers, json={"handler_id": "HND-01"}
    )
    client.post(
        "/api/claims/CLM-1008/confirm-payment",
        headers=headers,
        json={"handler_id": "HND-02", "amount": 1250},
    )
    messages = [r.getMessage() for r in caplog.records if r.name == "undercover.claims"]
    assert messages == [
        "claim.status request_id=req-7 claim_id=CLM-1008 from=waiting to=in_progress",
        "claim.status request_id=req-7 claim_id=CLM-1008 from=in_progress "
        "to=waiting_for_signoff",
        "decision.recorded request_id=req-7 claim_id=CLM-1008 decision=approve "
        "payout_cents=125000",
        "payment.refused request_id=req-7 claim_id=CLM-1008 reason=The payout of "
        "$1,250.00 is over the $1,000.00 limit, so a handler must sign off and "
        "confirm the payment",
        "authorization request_id=req-7 action=sign_off claim_id=CLM-1008 "
        "handler_id=HND-01 allowed=True reason=can_approve_over_limit",
        "claim.status request_id=req-7 claim_id=CLM-1008 from=waiting_for_signoff "
        "to=decided",
        "claim.signed_off request_id=req-7 claim_id=CLM-1008 handler_id=HND-01",
        "authorization request_id=req-7 action=confirm_payment claim_id=CLM-1008 "
        "handler_id=HND-02 allowed=True reason=can_approve_over_limit",
        "payment.recorded request_id=req-7 claim_id=CLM-1008 amount_cents=125000 "
        "authorized_by=HND-02",
    ]


def test_failed_runs_are_logged(client, caplog):
    caplog.set_level(logging.INFO)
    headers = {"X-Request-ID": "req-8"}
    body = {"thread_id": "t-1", "reason": "Failed"}
    for _ in range(2):
        client.post("/api/claims/CLM-1001/start", headers=headers)
        client.post("/api/claims/CLM-1001/release", headers=headers, json=body)
    messages = [r.getMessage() for r in caplog.records if r.name == "undercover.claims"]
    assert messages == [
        "claim.status request_id=req-8 claim_id=CLM-1001 from=waiting to=in_progress",
        "claim.status request_id=req-8 claim_id=CLM-1001 from=in_progress to=waiting",
        "claim.run_failed request_id=req-8 claim_id=CLM-1001 thread_id=t-1 "
        "failed_runs=1",
        "claim.status request_id=req-8 claim_id=CLM-1001 from=waiting to=in_progress",
        "claim.status request_id=req-8 claim_id=CLM-1001 from=in_progress "
        "to=left_for_handler",
        "claim.run_failed request_id=req-8 claim_id=CLM-1001 thread_id=t-1 "
        "failed_runs=2",
    ]
