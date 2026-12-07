"""The routes for the records the agent reads: policies, claim history, handlers."""

from fastapi import APIRouter

from backend import records
from backend.routes import Db, not_found
from backend.schemas import ClaimHistory, Handler, Policy

router = APIRouter()


@router.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, db: Db) -> Policy:
    """Get a policy with its plan's limits and its add-ons."""
    policy = records.get_policy(db, policy_id)
    if policy is None:
        raise not_found("Policy", policy_id)
    return policy


@router.get("/api/customers/{customer_id}/history", operation_id="get_claim_history")
def get_claim_history(customer_id: str, db: Db) -> ClaimHistory:
    """Get a customer's previous claims, without their personal details."""
    history = records.get_claim_history(db, customer_id)
    if history is None:
        raise not_found("Customer", customer_id)
    return history


@router.get("/api/handlers", operation_id="list_handlers")
def list_handlers(db: Db) -> list[Handler]:
    """List the claims handlers."""
    return records.list_handlers(db)
