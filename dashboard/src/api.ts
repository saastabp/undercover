export type Status =
  | "waiting"
  | "in_progress"
  | "waiting_for_signoff"
  | "decided"
  | "left_for_handler";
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

export interface FailedRun {
  thread_id: string;
  reason: string;
  failed_at: string;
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
  failed_runs: FailedRun[];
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
  /** Null unless the add-on raises the electronics limit. */
  electronics_per_item_limit: number | null;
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

export type StepKind = "tool_call" | "tool_result" | "read" | "reply" | "note";

export interface Step {
  step_id: number;
  claim_id: string;
  thread_id: string;
  kind: StepKind;
  detail: string;
  created_at: string;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

export type TodoStatus = "to_do" | "in_progress" | "done" | "left_for_handler";

/** One item on a run's to-do list. */
export interface Todo {
  position: number;
  content: string;
  status: TodoStatus;
}

/** A run of the queue agent. ended_at and summary are null while it runs. */
export interface Run {
  run_id: string;
  cap: number;
  started_at: string;
  ended_at: string | null;
  summary: string | null;
  todos: Todo[];
}

/** A response from the backend other than 2xx, with its HTTP status. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** The error for a response other than 2xx, with the backend's reason when it gave one. */
async function failure(response: Response, path: string): Promise<ApiError> {
  const json = response.headers
    .get("content-type")
    ?.startsWith("application/json");
  const reason = json
    ? ((await response.json()) as { detail: string }).detail
    : `The backend answered ${String(response.status)} to ${path}`;
  return new ApiError(response.status, reason);
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw await failure(response, path);
  }
  return (await response.json()) as T;
}

async function post<T>(path: string, body: object): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw await failure(response, path);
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

/** The steps the agent took on a claim, oldest first. */
export function listSteps(claimId: string): Promise<Step[]> {
  return get(`/api/claims/${encodeURIComponent(claimId)}/steps`);
}

/** The claims handlers. */
export function listHandlers(): Promise<Handler[]> {
  return get("/api/handlers");
}

/** The queue agent's latest run, with its to-do list, or null before the first run. */
export function getCurrentRun(): Promise<Run | null> {
  return get("/api/runs/current");
}

/** The UnderCover Agent's instructions: for running the queue and for working a claim. */
export interface Instructions {
  queue: string;
  claim: string;
}

/** The UnderCover Agent's instructions. */
export function getInstructions(): Promise<Instructions> {
  return get("/api/instructions");
}

/** A handler's sign-off of an approval over the limit. It pays nothing. */
export function signOff(claimId: string, handlerId: string): Promise<Claim> {
  return post(`/api/claims/${encodeURIComponent(claimId)}/sign-off`, {
    handler_id: handlerId,
  });
}

/** A handler's confirmation of a signed-off claim's payment. */
export function confirmPayment(
  claimId: string,
  handlerId: string,
  amount: number,
): Promise<Claim> {
  return post(`/api/claims/${encodeURIComponent(claimId)}/confirm-payment`, {
    handler_id: handlerId,
    amount,
  });
}
