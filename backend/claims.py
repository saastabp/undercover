"""Claims: the queue, each claim in full, and the rules for changing them."""

import json
import logging
import sqlite3
from dataclasses import dataclass
from typing import NoReturn

from backend.db import cents, dollars, now, setting
from backend.errors import RuleError
from backend.schemas import (
    Claim,
    ClaimStatus,
    ClaimSummary,
    Decision,
    DecisionKind,
    FailedRun,
    Payment,
    PaymentState,
    SignOff,
    Step,
    StepKind,
)

logger = logging.getLogger("undercover.claims")

AGENT = "agent"
AGENT_NAME = "UnderCover Agent"
WAITING: ClaimStatus = "waiting"
IN_PROGRESS: ClaimStatus = "in_progress"
WAITING_FOR_SIGNOFF: ClaimStatus = "waiting_for_signoff"
DECIDED: ClaimStatus = "decided"
LEFT_FOR_HANDLER: ClaimStatus = "left_for_handler"
# A claim whose runs fail this many times is left for a handler.
MAX_FAILED_RUNS = 2

QUEUE_SQL = """
SELECT c.claim_id, c.submitted_on, json_extract(cu.data, '$.name') AS customer_name,
       c.claim_type, c.amount_claimed_cents, c.status, d.decision, d.payout_cents,
       p.claim_id IS NOT NULL AS paid, s.claim_id IS NOT NULL AS signed_off
FROM claims c
JOIN customers cu ON cu.customer_id = c.customer_id
LEFT JOIN decisions d ON d.claim_id = c.claim_id
LEFT JOIN payments p ON p.claim_id = c.claim_id
LEFT JOIN sign_offs s ON s.claim_id = c.claim_id
ORDER BY c.submitted_on, c.claim_id
"""
CLAIM_SQL = """
SELECT c.*, json_extract(cu.data, '$.name') AS customer_name
FROM claims c
JOIN customers cu ON cu.customer_id = c.customer_id
WHERE c.claim_id = ?
"""
DECISION_SQL = """
SELECT decision, payout_cents, reason, policy_section, decided_at
FROM decisions
WHERE claim_id = ?
"""
SIGN_OFF_SQL = """
SELECT s.handler_id, h.name, s.signed_off_at
FROM sign_offs s
JOIN handlers h ON h.handler_id = s.handler_id
WHERE s.claim_id = ?
"""
PAYMENT_SQL = """
SELECT p.amount_cents, p.authorized_by, h.name, p.paid_at
FROM payments p
LEFT JOIN handlers h ON h.handler_id = p.authorized_by
WHERE p.claim_id = ?
"""
STEPS_SQL = """
SELECT step_id, claim_id, thread_id, kind, detail, created_at
FROM steps
WHERE claim_id = ?
ORDER BY step_id
"""
FAILED_RUNS_SQL = """
SELECT thread_id, reason, failed_at
FROM failed_runs
WHERE claim_id = ?
ORDER BY failure_id
"""


@dataclass(frozen=True)
class NewDecision:
    """A decision on a claim, as the agent sends it to be recorded.

    Parameters
    ----------
    decision : DecisionKind
        ``approve``, ``decline`` or ``refer``.
    payout_cents : int
        The payout in cents: above 0 for an approval, 0 otherwise.
    reason : str
        The reason, in two or three sentences.
    policy_section : str
        The relevant section of the policy wording.
    """

    decision: DecisionKind
    payout_cents: int
    reason: str
    policy_section: str


def payment_state(paid: bool, signed_off: bool) -> PaymentState | None:
    """Say where a claim's payment stands.

    Parameters
    ----------
    paid : bool
        Whether a payment has been recorded.
    signed_off : bool
        Whether a handler has signed off the claim.

    Returns
    -------
    PaymentState or None
        ``"paid"``, ``"to_confirm"`` when signed off but not yet paid, or None.
    """
    if paid:
        return "paid"
    if signed_off:
        return "to_confirm"
    return None


def list_claims(db: sqlite3.Connection) -> list[ClaimSummary]:
    """List the claims queue, oldest first.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.

    Returns
    -------
    list[ClaimSummary]
        One summary per claim, ordered by date submitted, then claim ID.
    """
    return [
        ClaimSummary(
            claim_id=row["claim_id"],
            submitted_on=row["submitted_on"],
            customer_name=row["customer_name"],
            claim_type=row["claim_type"],
            amount_claimed=dollars(row["amount_claimed_cents"]),
            status=row["status"],
            decision=row["decision"],
            payout=_money(row["payout_cents"]),
            payment=payment_state(bool(row["paid"]), bool(row["signed_off"])),
        )
        for row in db.execute(QUEUE_SQL)
    ]


def get_claim(db: sqlite3.Connection, claim_id: str) -> Claim | None:
    """Get one claim in full, with its decision, sign-off and payment.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID, such as ``CLM-1001``.

    Returns
    -------
    Claim or None
        The claim, or None if there is no such claim. Its decision, sign-off and
        payment are each None until they exist. Its failed runs are listed
        oldest first.
    """
    row = db.execute(CLAIM_SQL, (claim_id,)).fetchone()
    if row is None:
        return None
    decision = db.execute(DECISION_SQL, (claim_id,)).fetchone()
    sign_off = db.execute(SIGN_OFF_SQL, (claim_id,)).fetchone()
    payment = db.execute(PAYMENT_SQL, (claim_id,)).fetchone()
    failed_runs = [
        FailedRun.model_validate(dict(r))
        for r in db.execute(FAILED_RUNS_SQL, (claim_id,))
    ]
    return Claim(
        claim_id=row["claim_id"],
        policy_id=row["policy_id"],
        customer_id=row["customer_id"],
        customer_name=row["customer_name"],
        claim_type=row["claim_type"],
        submitted_on=row["submitted_on"],
        incident_date=row["incident_date"],
        incident_location=row["incident_location"],
        summary=row["summary"],
        story=row["story"],
        items=json.loads(row["items"]),
        documents=json.loads(row["documents"]),
        amount_claimed=dollars(row["amount_claimed_cents"]),
        status=row["status"],
        decision=_decision(decision),
        sign_off=_sign_off(sign_off),
        payment=_payment(payment),
        payment_state=payment_state(payment is not None, sign_off is not None),
        failed_runs=failed_runs,
    )


def move(
    db: sqlite3.Connection,
    claim_id: str,
    from_status: ClaimStatus,
    to_status: ClaimStatus,
) -> None:
    """Change a claim's status, if it is in the status the move starts from.

    Every change of status goes through here. The check and the change are one
    SQL statement, so two requests can't both make the same move.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection, inside a transaction.
    claim_id : str
        The claim's ID.
    from_status : ClaimStatus
        The status the claim must be in.
    to_status : ClaimStatus
        The status it moves to.

    Raises
    ------
    RuleError
        404 if there is no such claim, or 409 if it isn't in ``from_status``.
    """
    moved = db.execute(
        "UPDATE claims SET status = ? WHERE claim_id = ? AND status = ?",
        (to_status, claim_id, from_status),
    ).rowcount
    if not moved:
        current = _status(db, claim_id)
        raise RuleError(409, f"Claim {claim_id} is {current}, not {from_status}")
    logger.info(
        "claim.status claim_id=%s from=%s to=%s",
        claim_id,
        from_status,
        to_status,
    )


def start_claim(db: sqlite3.Connection, claim_id: str) -> None:
    """Start work on a waiting claim.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.

    Raises
    ------
    RuleError
        404 if there is no such claim, or 409 if it isn't waiting.
    """
    with db:
        move(db, claim_id, WAITING, IN_PROGRESS)


def release_claim(
    db: sqlite3.Connection, claim_id: str, thread_id: str, reason: str
) -> None:
    """Record a failed run on a claim in progress, and release the claim.

    A run fails when it ends without a decision. After its first failed run the
    claim goes back to the queue to be tried again. After its second it is left
    for a handler.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    thread_id : str
        The run that failed.
    reason : str
        Why it failed, such as the error it failed with.

    Raises
    ------
    RuleError
        404 if there is no such claim, or 409 if it isn't in progress.
    """
    failed_before = db.execute(
        "SELECT COUNT(*) FROM failed_runs WHERE claim_id = ?", (claim_id,)
    ).fetchone()[0]
    failures = failed_before + 1
    to_status = LEFT_FOR_HANDLER if failures >= MAX_FAILED_RUNS else WAITING
    with db:
        move(db, claim_id, IN_PROGRESS, to_status)
        db.execute(
            "INSERT INTO failed_runs (claim_id, thread_id, reason, failed_at) "
            "VALUES (?, ?, ?, ?)",
            (claim_id, thread_id, reason, now()),
        )
    logger.info(
        "claim.run_failed claim_id=%s thread_id=%s failed_runs=%s",
        claim_id,
        thread_id,
        failures,
    )


def record_step(
    db: sqlite3.Connection, claim_id: str, thread_id: str, kind: StepKind, detail: str
) -> Step:
    """Record one step the agent took on a claim.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    thread_id : str
        The run the step belongs to.
    kind : StepKind
        What sort of step it is, such as ``tool_call``.
    detail : str
        What happened.

    Returns
    -------
    Step
        The step as recorded, with its ID and time.

    Raises
    ------
    RuleError
        404 if there is no such claim.
    """
    with db:
        _status(db, claim_id)
        # fetchall runs the INSERT to the end before the transaction commits.
        (row,) = db.execute(
            "INSERT INTO steps (claim_id, thread_id, kind, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "RETURNING step_id, claim_id, thread_id, kind, detail, created_at",
            (claim_id, thread_id, kind, detail, now()),
        ).fetchall()
    step = Step.model_validate(dict(row))
    logger.info(
        "step.recorded claim_id=%s step_id=%s kind=%s",
        claim_id,
        step.step_id,
        kind,
    )
    return step


def list_steps(db: sqlite3.Connection, claim_id: str) -> list[Step]:
    """List the steps the agent took on a claim, in the order it took them.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.

    Returns
    -------
    list[Step]
        The steps, oldest first.

    Raises
    ------
    RuleError
        404 if there is no such claim.
    """
    _status(db, claim_id)
    return [
        Step.model_validate(dict(row)) for row in db.execute(STEPS_SQL, (claim_id,))
    ]


def record_decision(
    db: sqlite3.Connection, claim_id: str, decision: NewDecision
) -> None:
    """Record the agent's decision on a claim in progress.

    An approval over the payout approval limit waits for a handler's sign-off.
    Anything else is decided.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    decision : NewDecision
        The decision, its payout, its reason and the relevant policy section.

    Raises
    ------
    RuleError
        404 if there is no such claim, or 409 if it isn't in progress.
    """
    over_limit = (
        decision.decision == "approve" and decision.payout_cents > _limit_cents(db)
    )
    with db:
        move(db, claim_id, IN_PROGRESS, WAITING_FOR_SIGNOFF if over_limit else DECIDED)
        db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
            (
                claim_id,
                decision.decision,
                decision.payout_cents,
                decision.reason,
                decision.policy_section,
                now(),
            ),
        )
    logger.info(
        "decision.recorded claim_id=%s decision=%s payout_cents=%s",
        claim_id,
        decision.decision,
        decision.payout_cents,
    )


def pay_claim(db: sqlite3.Connection, claim_id: str, amount_cents: int) -> None:
    """Pay an approved claim, as the UnderCover Agent.

    Only a payout at or under the payout approval limit can be paid this way.
    Larger payouts are paid only through ``confirm_payment``, by a named handler.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    amount_cents : int
        The amount to pay, which must equal the approved payout.

    Raises
    ------
    RuleError
        404 if there is no such claim, or 409 if the payment isn't allowed.
    """
    with db:
        payout_cents = _payable(db, claim_id, amount_cents)
        limit_cents = _limit_cents(db)
        if payout_cents > limit_cents:
            _refuse(
                claim_id,
                f"The payout of {_usd(payout_cents)} is over the {_usd(limit_cents)} "
                "limit, so a handler must sign off and confirm the payment",
            )
        _pay(db, claim_id, amount_cents, AGENT)


def sign_off(db: sqlite3.Connection, claim_id: str, handler_id: str) -> None:
    """Sign off an approval over the limit. This doesn't pay it.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    handler_id : str
        The handler signing off.

    Raises
    ------
    RuleError
        404 if there is no such claim or handler, 403 if the handler can't approve
        payouts over the limit, or 409 if the claim isn't waiting for sign-off.
    """
    with db:
        _authorize(db, handler_id, claim_id, "sign_off")
        move(db, claim_id, WAITING_FOR_SIGNOFF, DECIDED)
        db.execute(
            "INSERT INTO sign_offs VALUES (?, ?, ?)", (claim_id, handler_id, now())
        )
    logger.info(
        "claim.signed_off claim_id=%s handler_id=%s",
        claim_id,
        handler_id,
    )


def confirm_payment(
    db: sqlite3.Connection, claim_id: str, handler_id: str, amount_cents: int
) -> None:
    """Pay a signed-off claim, with the handler who confirms it as its authorizer.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID.
    handler_id : str
        The handler confirming the payment.
    amount_cents : int
        The amount to pay, which must equal the approved payout.

    Raises
    ------
    RuleError
        404 if there is no such claim or handler, 403 if the handler can't approve
        payouts over the limit, or 409 if the payment isn't allowed.
    """
    with db:
        _authorize(db, handler_id, claim_id, "confirm_payment")
        _payable(db, claim_id, amount_cents)
        signed_off = db.execute(
            "SELECT 1 FROM sign_offs WHERE claim_id = ?", (claim_id,)
        ).fetchone()
        if signed_off is None:
            _refuse(claim_id, f"Claim {claim_id} hasn't been signed off")
        _pay(db, claim_id, amount_cents, handler_id)


def _status(db: sqlite3.Connection, claim_id: str) -> str:
    """Return a claim's status, or raise a 404 if there is no such claim."""
    row = db.execute(
        "SELECT status FROM claims WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise RuleError(404, f"Claim {claim_id} not found")
    return row["status"]


def _authorize(
    db: sqlite3.Connection, handler_id: str, claim_id: str, action: str
) -> None:
    """Check that a handler may approve payouts over the limit, and log the result."""
    row = db.execute(
        "SELECT can_approve_over_limit FROM handlers WHERE handler_id = ?",
        (handler_id,),
    ).fetchone()
    if row is None:
        raise RuleError(404, f"Handler {handler_id} not found")
    allowed = bool(row["can_approve_over_limit"])
    logger.info(
        "authorization action=%s claim_id=%s handler_id=%s allowed=%s reason=%s",
        action,
        claim_id,
        handler_id,
        allowed,
        "can_approve_over_limit" if allowed else "cannot_approve_over_limit",
    )
    if not allowed:
        raise RuleError(
            403, f"Handler {handler_id} can't approve payouts over the limit"
        )


def _payable(db: sqlite3.Connection, claim_id: str, amount_cents: int) -> int:
    """Check that a claim can be paid this amount, and return its approved payout."""
    _status(db, claim_id)
    decision = db.execute(
        "SELECT decision, payout_cents FROM decisions WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if decision is None or decision["decision"] != "approve":
        _refuse(claim_id, f"Claim {claim_id} has no approval to pay")
    paid = db.execute(
        "SELECT 1 FROM payments WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if paid is not None:
        _refuse(claim_id, f"Claim {claim_id} has already been paid")
    if amount_cents != decision["payout_cents"]:
        _refuse(
            claim_id,
            f"The amount {_usd(amount_cents)} isn't the approved payout of "
            f"{_usd(decision['payout_cents'])}",
        )
    return decision["payout_cents"]


def _pay(
    db: sqlite3.Connection, claim_id: str, amount_cents: int, authorized_by: str
) -> None:
    """Record a payment and who authorized it."""
    db.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?)",
        (claim_id, amount_cents, authorized_by, now()),
    )
    logger.info(
        "payment.recorded claim_id=%s amount_cents=%s authorized_by=%s",
        claim_id,
        amount_cents,
        authorized_by,
    )


def _refuse(claim_id: str, detail: str) -> NoReturn:
    """Log a refused payment, then raise a 409."""
    logger.warning("payment.refused claim_id=%s reason=%s", claim_id, detail)
    raise RuleError(409, detail)


def _limit_cents(db: sqlite3.Connection) -> int:
    """Return the payout approval limit in cents."""
    return cents(setting(db, "payout_approval_limit"))


def _usd(amount_cents: int) -> str:
    """Format cents as US dollars, such as $1,250.00."""
    return f"${dollars(amount_cents):,.2f}"


def _money(amount_cents: int | None) -> float | None:
    """Convert cents to dollars, keeping a missing amount missing."""
    if amount_cents is None:
        return None
    return dollars(amount_cents)


def _decision(row: sqlite3.Row | None) -> Decision | None:
    """Shape a decision row for the API."""
    if row is None:
        return None
    return Decision(
        decision=row["decision"],
        payout=dollars(row["payout_cents"]),
        reason=row["reason"],
        policy_section=row["policy_section"],
        decided_at=row["decided_at"],
    )


def _sign_off(row: sqlite3.Row | None) -> SignOff | None:
    """Shape a sign-off row for the API."""
    if row is None:
        return None
    return SignOff(
        handler_id=row["handler_id"],
        handler_name=row["name"],
        signed_off_at=row["signed_off_at"],
    )


def _payment(row: sqlite3.Row | None) -> Payment | None:
    """Shape a payment row for the API, naming who authorized it."""
    if row is None:
        return None
    return Payment(
        amount=dollars(row["amount_cents"]),
        authorized_by=row["authorized_by"],
        authorized_by_name=row["name"] or AGENT_NAME,
        paid_at=row["paid_at"],
    )
