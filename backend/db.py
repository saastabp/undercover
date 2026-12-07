"""The UnderCover database: its tables, its seed data and its connections."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_DB = ROOT / "backend" / "undercover.db"
SEED_FILES = (
    "claims.json",
    "policies.json",
    "customers.json",
    "plans.json",
    "company.json",
    "handlers.json",
)
COUNT_QUERIES = {
    "claims": "SELECT COUNT(*) FROM claims",
    "policies": "SELECT COUNT(*) FROM policies",
    "customers": "SELECT COUNT(*) FROM customers",
    "handlers": "SELECT COUNT(*) FROM handlers",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    policy_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    claim_type TEXT NOT NULL,
    submitted_on TEXT NOT NULL,
    incident_date TEXT NOT NULL,
    incident_location TEXT NOT NULL,
    summary TEXT NOT NULL,
    story TEXT NOT NULL,
    items TEXT NOT NULL,
    documents TEXT NOT NULL,
    amount_claimed_cents INTEGER NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (policy_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers (customer_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plans (plan TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS add_ons (add_on TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS handlers (
    handler_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    can_approve_over_limit INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    decision TEXT NOT NULL,
    payout_cents INTEGER NOT NULL,
    reason TEXT NOT NULL,
    policy_section TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sign_offs (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    handler_id TEXT NOT NULL REFERENCES handlers,
    signed_off_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    claim_id TEXT PRIMARY KEY REFERENCES claims,
    amount_cents INTEGER NOT NULL,
    authorized_by TEXT NOT NULL,
    paid_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    step_id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims,
    thread_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS failed_runs (
    failure_id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL REFERENCES claims,
    thread_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    failed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    cap INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS todos (
    run_id TEXT NOT NULL REFERENCES runs,
    position INTEGER NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
);
"""


def db_path() -> Path:
    """Return the path of the database file.

    Returns
    -------
    Path
        The path in ``UNDERCOVER_DB``, or ``backend/undercover.db`` if it is not set.
    """
    return Path(os.environ.get("UNDERCOVER_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    """Open a connection to the database.

    Returns
    -------
    sqlite3.Connection
        A connection that returns rows by column name, with foreign keys enforced.
    """
    db = sqlite3.connect(db_path(), check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def load_json(name: str) -> Any:
    """Read one JSON file from ``data/``.

    Parameters
    ----------
    name : str
        The file name, such as ``claims.json``.

    Returns
    -------
    Any
        The parsed JSON.
    """
    return json.loads((DATA_DIR / name).read_text())


def cents(amount: float | Decimal) -> int:
    """Convert a dollar amount to whole cents, exactly.

    Parameters
    ----------
    amount : float or Decimal
        An amount in US dollars with at most two decimal places.

    Returns
    -------
    int
        The amount in cents.

    Examples
    --------
    >>> cents(1000.01)
    100001
    """
    return int((Decimal(str(amount)) * 100).to_integral_value())


def dollars(amount_cents: int) -> float:
    """Convert whole cents to dollars.

    Parameters
    ----------
    amount_cents : int
        An amount in cents.

    Returns
    -------
    float
        The amount in US dollars.
    """
    return amount_cents / 100


def now() -> str:
    """Return the time now in UTC, to the second, as every record stores it.

    Returns
    -------
    str
        The time in ISO 8601 format, such as ``2026-12-05T05:37:34+00:00``.
    """
    return datetime.now(UTC).isoformat(timespec="seconds")


def setting(db: sqlite3.Connection, key: str) -> Any:
    """Read one company setting.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.
    key : str
        The setting's name, such as ``payout_approval_limit``.

    Returns
    -------
    Any
        The setting's value.
    """
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"])


def init_db() -> dict[str, int]:
    """Create the tables, and seed them from ``data/`` if they are empty.

    Returns
    -------
    dict[str, int]
        The number of claims, policies, customers and handlers.
    """
    with closing(connect()) as db, db:
        db.executescript(SCHEMA)
        if db.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == 0:
            seed(db)
        return counts(db)


def counts(db: sqlite3.Connection) -> dict[str, int]:
    """Count the records loaded from ``data/``.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection.

    Returns
    -------
    dict[str, int]
        The number of claims, policies, customers and handlers.
    """
    return {
        table: db.execute(sql).fetchone()[0] for table, sql in COUNT_QUERIES.items()
    }


def seed(db: sqlite3.Connection) -> None:
    """Load the six seed files into empty tables.

    Every claim starts in the ``waiting`` state.

    Parameters
    ----------
    db : sqlite3.Connection
        An open connection with the tables created.
    """
    data = {name: load_json(name) for name in SEED_FILES}
    db.executemany(
        "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'waiting')",
        [
            (
                claim["claim_id"],
                claim["policy_id"],
                claim["customer_id"],
                claim["claim_type"],
                claim["submitted_on"],
                claim["incident_date"],
                claim["incident_location"],
                claim["summary"],
                claim["story"],
                json.dumps(claim["items"]),
                json.dumps(claim["documents"]),
                cents(claim["amount_claimed"]),
            )
            for claim in data["claims.json"]
        ],
    )
    db.executemany(
        "INSERT INTO policies VALUES (?, ?)",
        [(policy["policy_id"], json.dumps(policy)) for policy in data["policies.json"]],
    )
    db.executemany(
        "INSERT INTO customers VALUES (?, ?)",
        [
            (customer["customer_id"], json.dumps(customer))
            for customer in data["customers.json"]
        ],
    )
    plans = data["plans.json"]
    db.executemany(
        "INSERT INTO plans VALUES (?, ?)",
        [(plan["plan"], json.dumps(plan)) for plan in plans["plans"]],
    )
    db.executemany(
        "INSERT INTO add_ons VALUES (?, ?)",
        [(add_on["add_on"], json.dumps(add_on)) for add_on in plans["add_ons"]],
    )
    settings = {
        **data["company.json"],
        "deductible_applies_to": plans["deductible_applies_to"],
    }
    db.executemany(
        "INSERT INTO settings VALUES (?, ?)",
        [(key, json.dumps(value)) for key, value in settings.items()],
    )
    db.executemany(
        "INSERT INTO handlers VALUES (?, ?, ?, ?)",
        [
            (
                handler["handler_id"],
                handler["name"],
                handler["role"],
                handler["can_approve_over_limit"],
            )
            for handler in data["handlers.json"]
        ],
    )
