import type { components } from "./schema";

/** The API's schemas, generated from backend/openapi.json by `npm run api:types`. */
type Schemas = components["schemas"];

export type ClaimSummary = Schemas["ClaimSummary"];
export type Claim = Schemas["Claim"];
export type Decision = Schemas["Decision"];
export type SignOff = Schemas["SignOff"];
export type Payment = Schemas["Payment"];
export type FailedRun = Schemas["FailedRun"];
export type Policy = Schemas["Policy"];
export type AddOn = Schemas["AddOn"];
export type ClaimHistory = Schemas["ClaimHistory"];
export type Step = Schemas["Step"];
export type Handler = Schemas["Handler"];
export type Todo = Schemas["Todo"];
export type Run = Schemas["Run"];
export type Instructions = Schemas["Instructions"];

export type Status = Claim["status"];
export type DecisionKind = Decision["decision"];
export type PaymentState = NonNullable<Claim["payment_state"]>;
export type StepKind = Step["kind"];
export type TodoStatus = Todo["status"];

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

/** The UnderCover Agent's instructions. */
export function getInstructions(): Promise<Instructions> {
  return get("/api/instructions");
}

/** A handler's sign-off of an approval over the limit. It pays nothing. */
export function signOff(claimId: string, handlerId: string): Promise<Claim> {
  const body: Schemas["SignOffIn"] = { handler_id: handlerId };
  return post(`/api/claims/${encodeURIComponent(claimId)}/sign-off`, body);
}

/** A handler's confirmation of a signed-off claim's payment. */
export function confirmPayment(
  claimId: string,
  handlerId: string,
  amount: number,
): Promise<Claim> {
  const body: Schemas["ConfirmPaymentIn"] = { handler_id: handlerId, amount };
  return post(
    `/api/claims/${encodeURIComponent(claimId)}/confirm-payment`,
    body,
  );
}
