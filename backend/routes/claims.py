"""The routes for the claims queue, each claim, and the steps the agent takes."""

import sqlite3
from typing import Any

from fastapi import APIRouter

from backend import claims
from backend.db import cents
from backend.routes import Db, not_found
from backend.schemas import (
    ConfirmPaymentIn,
    DecisionIn,
    PaymentIn,
    ReleaseIn,
    SignOffIn,
    StepIn,
)

router = APIRouter()


@router.get("/api/claims", operation_id="list_claims")
def list_claims(db: Db) -> list[dict[str, Any]]:
    """List the claims queue, oldest first."""
    return claims.list_claims(db)


@router.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, db: Db) -> dict[str, Any]:
    """Get a claim in full, with its decision, sign-off and payment."""
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, db: Db) -> dict[str, Any]:
    """Start work on a waiting claim."""
    claims.start_claim(db, claim_id)
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, body: ReleaseIn, db: Db) -> dict[str, Any]:
    """Record a failed run; the claim is queued again, or left for a handler."""
    claims.release_claim(db, claim_id, body.thread_id, body.reason)
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, step: StepIn, db: Db) -> dict[str, Any]:
    """Record one step the agent took on a claim."""
    return claims.record_step(db, claim_id, step.thread_id, step.kind, step.detail)


@router.get("/api/claims/{claim_id}/steps", operation_id="list_steps")
def list_steps(claim_id: str, db: Db) -> list[dict[str, Any]]:
    """List the steps the agent took on a claim, oldest first."""
    return claims.list_steps(db, claim_id)


@router.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, body: DecisionIn, db: Db) -> dict[str, Any]:
    """Record a decision on a claim in progress; large approvals wait for sign-off."""
    decision = claims.Decision(
        body.decision, cents(body.payout), body.reason, body.policy_section
    )
    claims.record_decision(db, claim_id, decision)
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/payments", operation_id="pay_claim")
def pay_claim(claim_id: str, body: PaymentIn, db: Db) -> dict[str, Any]:
    """Pay an approved claim within the payout approval limit."""
    claims.pay_claim(db, claim_id, cents(body.amount))
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(claim_id: str, body: SignOffIn, db: Db) -> dict[str, Any]:
    """Sign off an approval over the payout approval limit, without paying it."""
    claims.sign_off(db, claim_id, body.handler_id)
    return _claim(db, claim_id)


@router.post("/api/claims/{claim_id}/confirm-payment", operation_id="confirm_payment")
def confirm_payment(claim_id: str, body: ConfirmPaymentIn, db: Db) -> dict[str, Any]:
    """Pay a signed-off claim, as the handler who confirms the payment."""
    claims.confirm_payment(db, claim_id, body.handler_id, cents(body.amount))
    return _claim(db, claim_id)


def _claim(db: sqlite3.Connection, claim_id: str) -> dict[str, Any]:
    """Get a claim in full, or raise a 404."""
    claim = claims.get_claim(db, claim_id)
    if claim is None:
        raise not_found("Claim", claim_id)
    return claim
