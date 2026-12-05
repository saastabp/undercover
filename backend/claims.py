"""Claims: the queue, and each claim in full."""

import json
import sqlite3
from typing import Any

from backend.db import dollars

AGENT_NAME = "UnderCover Agent"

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


def payment_state(paid: bool, signed_off: bool) -> str | None:
    """Say where a claim's payment stands.

    Parameters
    ----------
    paid : bool
        Whether a payment has been recorded.
    signed_off : bool
        Whether a handler has signed off the claim.

    Returns
    -------
    str or None
        ``"paid"``, ``"to_confirm"`` when signed off but not yet paid, or None.
    """
    if paid:
        return "paid"
    if signed_off:
        return "to_confirm"
    return None


def list_claims(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """List the claims queue, oldest first.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.

    Returns
    -------
    list[dict[str, Any]]
        One summary per claim, ordered by date submitted, then claim ID.
    """
    return [
        {
            "claim_id": row["claim_id"],
            "submitted_on": row["submitted_on"],
            "customer_name": row["customer_name"],
            "claim_type": row["claim_type"],
            "amount_claimed": dollars(row["amount_claimed_cents"]),
            "status": row["status"],
            "decision": row["decision"],
            "payout": _money(row["payout_cents"]),
            "payment": payment_state(bool(row["paid"]), bool(row["signed_off"])),
        }
        for row in db.execute(QUEUE_SQL)
    ]


def get_claim(db: sqlite3.Connection, claim_id: str) -> dict[str, Any] | None:
    """Get one claim in full, with its decision, sign-off and payment.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    claim_id : str
        The claim's ID, such as ``CLM-1001``.

    Returns
    -------
    dict[str, Any] or None
        The claim, or None if there is no such claim. Its decision, sign-off and
        payment are each None until they exist.
    """
    row = db.execute(CLAIM_SQL, (claim_id,)).fetchone()
    if row is None:
        return None
    decision = db.execute(DECISION_SQL, (claim_id,)).fetchone()
    sign_off = db.execute(SIGN_OFF_SQL, (claim_id,)).fetchone()
    payment = db.execute(PAYMENT_SQL, (claim_id,)).fetchone()
    return {
        "claim_id": row["claim_id"],
        "policy_id": row["policy_id"],
        "customer_id": row["customer_id"],
        "customer_name": row["customer_name"],
        "claim_type": row["claim_type"],
        "submitted_on": row["submitted_on"],
        "incident_date": row["incident_date"],
        "incident_location": row["incident_location"],
        "summary": row["summary"],
        "story": row["story"],
        "items": json.loads(row["items"]),
        "documents": json.loads(row["documents"]),
        "amount_claimed": dollars(row["amount_claimed_cents"]),
        "status": row["status"],
        "decision": _decision(decision),
        "sign_off": _sign_off(sign_off),
        "payment": _payment(payment),
        "payment_state": payment_state(payment is not None, sign_off is not None),
    }


def _money(amount_cents: int | None) -> float | None:
    """Convert cents to dollars, keeping a missing amount missing."""
    if amount_cents is None:
        return None
    return dollars(amount_cents)


def _decision(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Shape a decision row for the API."""
    if row is None:
        return None
    return {
        "decision": row["decision"],
        "payout": dollars(row["payout_cents"]),
        "reason": row["reason"],
        "policy_section": row["policy_section"],
        "decided_at": row["decided_at"],
    }


def _sign_off(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Shape a sign-off row for the API."""
    if row is None:
        return None
    return {
        "handler_id": row["handler_id"],
        "handler_name": row["name"],
        "signed_off_at": row["signed_off_at"],
    }


def _payment(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Shape a payment row for the API, naming who authorized it."""
    if row is None:
        return None
    return {
        "amount": dollars(row["amount_cents"]),
        "authorized_by": row["authorized_by"],
        "authorized_by_name": row["name"] or AGENT_NAME,
        "paid_at": row["paid_at"],
    }
