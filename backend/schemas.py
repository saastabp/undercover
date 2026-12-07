"""The API's names and request models.

Each set of names, such as the claim states, is defined once here as a
``Literal`` type. The rule modules type their constants with them, so pyright
catches a misspelling. This module imports nothing from the backend, so every
other module can import it.
"""

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

ClaimStatus = Literal[
    "waiting", "in_progress", "waiting_for_signoff", "decided", "left_for_handler"
]
"""Where a claim stands."""
DecisionKind = Literal["approve", "decline", "refer"]
"""What the agent decided on a claim."""
PaymentState = Literal["paid", "to_confirm"]
"""Where a claim's payment stands, once it is paid or signed off."""
StepKind = Literal["tool_call", "tool_result", "read", "reply", "note"]
"""What sort of step the agent took on a claim."""
TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]
"""Where an item on a run's to-do list stands."""
DocumentName = Literal["policy_wording", "claims_manual"]
"""The documents the agent looks things up in."""

Money = Annotated[Decimal, Field(ge=0, decimal_places=2)]


class ReleaseIn(BaseModel):
    """A failed run on a claim, which releases the claim."""

    thread_id: str = Field(min_length=1, description="The run that failed.")
    reason: str = Field(min_length=1, description="Why it failed.")


class RunIn(BaseModel):
    """A run of the queue agent, capped at a number of claims."""

    run_id: str = Field(min_length=1, description="The run's ID.")
    cap: int = Field(ge=1, description="The most claims the run may start.")


class TodoIn(BaseModel):
    """One item on a run's to-do list."""

    content: str = Field(min_length=1, description="What is to be done.")
    status: TodoStatus


class TodosIn(BaseModel):
    """A run's whole to-do list, in order."""

    todos: list[TodoIn]


class EndRunIn(BaseModel):
    """The end of a run, with its summary for the handlers."""

    summary: str = Field(min_length=1, description="The summary for the handlers.")


class StepIn(BaseModel):
    """One step the agent took on a claim."""

    thread_id: str = Field(min_length=1, description="The run the step belongs to.")
    kind: StepKind = Field(description="What sort of step it is.")
    detail: str = Field(min_length=1, description="What happened.")


class DecisionIn(BaseModel):
    """A decision on a claim: approve with a payout, or decline or refer with none."""

    decision: DecisionKind
    payout: Money = Field(description="US dollars; above 0 to approve, else 0.")
    reason: str = Field(min_length=1, description="Two or three sentences.")
    policy_section: str = Field(
        min_length=1, description="The relevant section of the policy wording."
    )

    @model_validator(mode="after")
    def payout_fits_decision(self) -> Self:
        """Check that an approval pays something and nothing else does.

        Returns
        -------
        Self
            The decision, unchanged.

        Raises
        ------
        ValueError
            If the payout doesn't fit the decision.
        """
        if self.decision == "approve" and self.payout == 0:
            raise ValueError("An approval needs a payout above 0")
        if self.decision != "approve" and self.payout != 0:
            raise ValueError("A decline or a referral has a payout of 0")
        return self


class PaymentIn(BaseModel):
    """A payment of an approved claim."""

    amount: Money = Field(gt=0, description="US dollars: the approved payout.")


class SignOffIn(BaseModel):
    """A handler's sign-off of an approval over the payout approval limit."""

    handler_id: str = Field(description="The handler signing off, such as HND-01.")


class ConfirmPaymentIn(BaseModel):
    """A handler's confirmation of the payment of a signed-off claim."""

    handler_id: str = Field(description="The handler confirming, such as HND-02.")
    amount: Money = Field(gt=0, description="US dollars: the approved payout.")
