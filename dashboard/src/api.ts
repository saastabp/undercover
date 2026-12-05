export type Status =
  "waiting" | "in_progress" | "waiting_for_signoff" | "decided";
export type DecisionKind = "approve" | "decline" | "refer";
export type PaymentState = "paid" | "to_confirm";

export interface ClaimSummary {
  claim_id: string;
  submitted_on: string;
  customer_name: string;
  claim_type: string;
  amount_claimed: number;
  status: Status;
  decision: DecisionKind | null;
  payout: number | null;
  payment: PaymentState | null;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Decision {
  decision: DecisionKind;
  payout: number;
  reason: string;
  policy_section: string;
  decided_at: string;
}

export interface SignOff {
  handler_id: string;
  handler_name: string;
  signed_off_at: string;
}

export interface Payment {
  amount: number;
  authorized_by: string;
  authorized_by_name: string;
  paid_at: string;
}

export interface Claim {
  claim_id: string;
  policy_id: string;
  customer_id: string;
  customer_name: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: Item[];
  documents: ClaimDocument[];
  amount_claimed: number;
  status: Status;
  decision: Decision | null;
  sign_off: SignOff | null;
  payment: Payment | null;
  payment_state: PaymentState | null;
}

export interface PlanLimits {
  plan: string;
  name: string;
  trip_cancellation_max: number;
  trip_delay_waiting_hours: number;
  trip_delay_max: number;
  baggage_delay_waiting_hours: number;
  baggage_delay_max: number;
  baggage_max: number;
  per_item_limit: number;
  passport_max: number;
  emergency_medical_max: number;
  deductible: number;
}

export interface AddOn {
  add_on: string;
  name: string;
  effect: string;
  electronics_per_item_limit?: number;
}

export interface Policy {
  policy_id: string;
  customer_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  sold_through: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
  status: string;
  plan_limits: PlanLimits;
  add_on_details: AddOn[];
  deductible_applies_to: string[];
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  incident_date: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface ClaimHistory {
  customer_id: string;
  previous_claims: PreviousClaim[];
}

/** A response from the backend other than 2xx, with its HTTP status. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, path: string) {
    super(`The backend answered ${String(status)} to ${path}`);
    this.status = status;
  }
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw new ApiError(response.status, path);
  }
  return (await response.json()) as T;
}

/** The queue, oldest first, in the order the backend gives. */
export function listClaims(): Promise<ClaimSummary[]> {
  return get("/api/claims");
}

/** One claim in full, with its decision, sign-off and payment. */
export function getClaim(claimId: string): Promise<Claim> {
  return get(`/api/claims/${encodeURIComponent(claimId)}`);
}

/** A policy with its plan's limits and its add-ons. */
export function getPolicy(policyId: string): Promise<Policy> {
  return get(`/api/policies/${encodeURIComponent(policyId)}`);
}

/** A customer's previous claims. */
export function getClaimHistory(customerId: string): Promise<ClaimHistory> {
  return get(`/api/customers/${encodeURIComponent(customerId)}/history`);
}
