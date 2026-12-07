"""The API's names, request models and response models.

Each set of names, such as the claim states, is defined once here as a
``Literal`` type. The rule modules type their constants with them, so pyright
catches a misspelling. This module imports nothing from the backend, so every
other module can import it.

Every field of a response model is required, with ``None`` where the value can
be null, so every key is always present in a response. Each model lists its
fields in the order the API returns them.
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


class Health(BaseModel):
    """The backend's health."""

    status: str


class ClaimSummary(BaseModel):
    """One claim in the queue, with where its decision and payment stand."""

    claim_id: str
    submitted_on: str
    customer_name: str
    claim_type: str
    amount_claimed: float = Field(description="US dollars.")
    status: ClaimStatus
    decision: DecisionKind | None = Field(description="Null until decided.")
    payout: float | None = Field(description="US dollars; null until decided.")
    payment: PaymentState | None = Field(
        description="Null until the claim is signed off or paid."
    )


class Item(BaseModel):
    """One item claimed for."""

    description: str
    category: str
    amount: float = Field(description="US dollars.")


class ClaimDocument(BaseModel):
    """A document sent with a claim, such as a receipt."""

    name: str
    type: str
    content: str


class Decision(BaseModel):
    """The agent's decision on a claim."""

    decision: DecisionKind
    payout: float = Field(description="US dollars; 0 unless approved.")
    reason: str
    policy_section: str
    decided_at: str


class SignOff(BaseModel):
    """A handler's sign-off of an approval over the payout approval limit."""

    handler_id: str
    handler_name: str
    signed_off_at: str


class Payment(BaseModel):
    """A payment of a claim, and who authorized it."""

    amount: float = Field(description="US dollars.")
    authorized_by: str = Field(description="A handler's ID, or agent.")
    authorized_by_name: str
    paid_at: str


class FailedRun(BaseModel):
    """A run of the agent that ended without deciding the claim."""

    thread_id: str
    reason: str
    failed_at: str


class Claim(BaseModel):
    """A claim in full, with its decision, sign-off, payment and failed runs."""

    claim_id: str
    policy_id: str
    customer_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    documents: list[ClaimDocument]
    amount_claimed: float = Field(description="US dollars.")
    status: ClaimStatus
    decision: Decision | None = Field(description="Null until decided.")
    sign_off: SignOff | None = Field(description="Null until signed off.")
    payment: Payment | None = Field(description="Null until paid.")
    payment_state: PaymentState | None = Field(
        description="Null until the claim is signed off or paid."
    )
    failed_runs: list[FailedRun] = Field(description="Oldest first.")


class Step(BaseModel):
    """One step the agent took on a claim."""

    step_id: int
    claim_id: str
    thread_id: str
    kind: StepKind
    detail: str
    created_at: str


class Trip(BaseModel):
    """The trip a policy covers."""

    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float = Field(description="US dollars.")


class PlanLimits(BaseModel):
    """A plan's limits, in US dollars, and its waiting periods, in hours."""

    plan: str
    name: str
    trip_cancellation_max: float
    trip_delay_waiting_hours: int
    trip_delay_max: float
    baggage_delay_waiting_hours: int
    baggage_delay_max: float
    baggage_max: float
    per_item_limit: float
    passport_max: float
    emergency_medical_max: float
    deductible: float


class AddOn(BaseModel):
    """An add-on to a policy, and what it changes."""

    add_on: str
    name: str
    effect: str
    electronics_per_item_limit: float | None = Field(
        description="US dollars; null unless the add-on raises the electronics limit."
    )


class Policy(BaseModel):
    """A policy, with its plan's limits and its add-ons."""

    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str
    plan_limits: PlanLimits
    add_on_details: list[AddOn]
    deductible_applies_to: list[str] = Field(
        description="The claim types the plan's deductible applies to."
    )


class PreviousClaim(BaseModel):
    """A claim the customer made before, and how it ended."""

    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float = Field(description="US dollars.")


class ClaimHistory(BaseModel):
    """A customer's previous claims, without their personal details."""

    customer_id: str
    previous_claims: list[PreviousClaim]


class Handler(BaseModel):
    """A claims handler."""

    handler_id: str
    name: str
    role: str
    can_approve_over_limit: bool


class Instructions(BaseModel):
    """The agents' instructions, as Markdown."""

    queue: str = Field(description="The queue agent's instructions.")
    claim: str = Field(description="The claim agent's instructions.")


class SectionHeading(BaseModel):
    """One section of a document, by number and heading."""

    section: int
    heading: str


class Section(BaseModel):
    """One numbered section of the policy wording or the claims manual."""

    document: DocumentName
    title: str = Field(description="The document's title, such as Claims manual.")
    section: int
    heading: str = Field(description="Such as 9. Repeat claims.")
    text: str = Field(description="The section's text, without its heading.")


class SearchMatch(BaseModel):
    """A section that mentions a search's phrase, with the lines that mention it."""

    document: DocumentName
    title: str
    section: int
    heading: str
    lines: list[str] = Field(
        description="Up to three lines, each cut to 300 characters."
    )


class Todo(BaseModel):
    """One item on a run's to-do list."""

    position: int
    content: str
    status: TodoStatus


class Run(BaseModel):
    """A run of the queue agent, with its to-do list."""

    run_id: str
    cap: int
    started_at: str
    ended_at: str | None = Field(description="Null while the run goes on.")
    summary: str | None = Field(description="Null while the run goes on.")
    todos: list[Todo] = Field(description="In order.")
