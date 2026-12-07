import pytest

from agent.api import Claim
from agent.report import NO_DECISION, claim_count, failure, released, report, usd

APPROVED: Claim = {
    "claim_id": "CLM-1001",
    "status": "decided",
    "decision": {"decision": "approve", "payout": 420.0},
    "payment_state": "paid",
    "failed_runs": [],
}
UNDECIDED: Claim = {
    "claim_id": "CLM-1001",
    "status": "waiting",
    "decision": None,
    "payment_state": None,
    "failed_runs": [{"reason": NO_DECISION}],
}


@pytest.mark.parametrize(
    ("payment_state", "status", "line"),
    [
        ("paid", "decided", "CLM-1001  decided  approve $420.00  paid"),
        (
            None,
            "waiting_for_signoff",
            "CLM-1001  waiting_for_signoff  approve $420.00  not paid",
        ),
    ],
)
def test_the_report_on_an_approval(payment_state, status, line):
    claim: Claim = {**APPROVED, "status": status, "payment_state": payment_state}
    assert report(claim) == line


def test_the_report_on_a_decline_names_no_payout():
    claim: Claim = {
        **APPROVED,
        "decision": {"decision": "decline", "payout": 0.0},
        "payment_state": None,
    }
    assert report(claim) == "CLM-1001  decided  decline"


def test_the_report_on_a_run_without_a_decision():
    assert report(UNDECIDED) == (
        "CLM-1001  waiting  The run ended without a decision. "
        "It is back in the queue for one more try"
    )


@pytest.mark.parametrize(("failed", "times"), [(2, "twice"), (3, "3 times")])
def test_a_claim_left_for_a_handler_says_how_often_it_failed(failed, times):
    claim: Claim = {
        **UNDECIDED,
        "status": "left_for_handler",
        "failed_runs": [{"reason": NO_DECISION}] * failed,
    }
    assert report(claim) == (
        f"CLM-1001  left_for_handler  The run ended without a decision. "
        f"It has failed {times}, so it is left for a handler"
    )
    assert released(NO_DECISION, claim) == (
        f"The run ended without a decision. The claim has failed {times}, "
        "so it is left for a handler."
    )


def test_the_release_note_on_a_claim_back_in_the_queue():
    assert released(NO_DECISION, UNDECIDED) == (
        "The run ended without a decision. The claim is back in the queue."
    )


def test_a_failure_names_the_error_or_the_interruption():
    assert failure(RuntimeError("The model is unavailable")) == (
        "The run failed with RuntimeError: The model is unavailable"
    )
    assert failure(KeyboardInterrupt()) == "The run was stopped by KeyboardInterrupt"


def test_money_is_in_dollars_and_cents():
    assert usd(2440) == "$2,440.00"
    assert usd(0.5) == "$0.50"


def test_one_claim_is_a_claim_and_any_other_number_claims():
    assert claim_count(1) == "1 claim"
    assert claim_count(0) == "0 claims"
    assert claim_count(5) == "5 claims"
