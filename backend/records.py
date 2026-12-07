"""The records the agent reads to decide a claim: policies, claim history, handlers."""

import json
import sqlite3
from typing import Any

from backend.db import setting

POLICY_SQL = "SELECT data FROM policies WHERE policy_id = ?"
PLAN_SQL = "SELECT data FROM plans WHERE plan = ?"
ADD_ONS_SQL = "SELECT data FROM add_ons"
CUSTOMER_SQL = "SELECT data FROM customers WHERE customer_id = ?"
HANDLERS_SQL = """
SELECT handler_id, name, role, can_approve_over_limit
FROM handlers
ORDER BY handler_id
"""


def get_policy(db: sqlite3.Connection, policy_id: str) -> dict[str, Any] | None:
    """Get a policy with its plan's limits and its add-ons.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    policy_id : str
        The policy's ID.

    Returns
    -------
    dict[str, Any] or None
        The policy, with its plan's limits, the details of each add-on it has and
        what the deductible applies to; or None if there is no such policy.
    """
    row = db.execute(POLICY_SQL, (policy_id,)).fetchone()
    if row is None:
        return None
    policy = json.loads(row["data"])
    plan = db.execute(PLAN_SQL, (policy["plan"],)).fetchone()
    add_ons = [json.loads(r["data"]) for r in db.execute(ADD_ONS_SQL)]
    return {
        **policy,
        "plan_limits": json.loads(plan["data"]),
        "add_on_details": [a for a in add_ons if a["add_on"] in policy["add_ons"]],
        "deductible_applies_to": setting(db, "deductible_applies_to"),
    }


def get_claim_history(
    db: sqlite3.Connection, customer_id: str
) -> dict[str, Any] | None:
    """Get a customer's previous claims, without their personal details.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    customer_id : str
        The customer's ID.

    Returns
    -------
    dict[str, Any] or None
        The customer's ID and previous claims, or None if there is no such
        customer.
    """
    row = db.execute(CUSTOMER_SQL, (customer_id,)).fetchone()
    if row is None:
        return None
    previous_claims = json.loads(row["data"])["previous_claims"]
    return {"customer_id": customer_id, "previous_claims": previous_claims}


def list_handlers(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """List the claims handlers.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.

    Returns
    -------
    list[dict[str, Any]]
        Each handler's ID, name and role, and whether they can approve payouts
        over the limit, in order of ID.
    """
    return [
        {**dict(row), "can_approve_over_limit": bool(row["can_approve_over_limit"])}
        for row in db.execute(HANDLERS_SQL)
    ]
