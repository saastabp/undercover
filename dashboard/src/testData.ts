import { vi } from "vitest";
import type {
  AddOn,
  Claim,
  ClaimHistory,
  ClaimSummary,
  Decision,
  FailedRun,
  Handler,
  Payment,
  Policy,
  Run,
  SignOff,
  Step,
  StepKind,
  Todo,
  TodoStatus,
} from "./api";

/** CLM-1001 from the seed data, shortened, before the agent has worked it. */
export const CLAIM: Claim = {
  claim_id: "CLM-1001",
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  customer_name: "Maya Patel",
  claim_type: "trip_delay",
  submitted_on: "2026-06-24",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  summary: "Flight home canceled by the airline, rebooked the next morning",
  story:
    "My flight home from Rome on June 18 was canceled by Meridian Air about two hours before departure because of a crew problem.",
  items: [
    {
      description: "Airport hotel, one night",
      category: "accommodation",
      amount: 245,
    },
    { description: "Dinner and breakfast", category: "meals", amount: 95 },
    {
      description: "Taxis between the airport and the hotel",
      category: "transport",
      amount: 80,
    },
  ],
  documents: [
    {
      name: "Meridian Air cancellation notice",
      type: "carrier_report",
      content:
        "Flight MA 611 Rome FCO to Newark EWR on June 18, 2026 was canceled because of crew availability.",
    },
    {
      name: "Hotel receipt",
      type: "receipt",
      content:
        "Hotel Aurelia Fiumicino. One night, June 18 to June 19, 2026. Total paid: $245.00.",
    },
  ],
  amount_claimed: 420,
  status: "waiting",
  decision: null,
  sign_off: null,
  payment: null,
  payment_state: null,
  failed_runs: [],
};

/** An approval of CLM-1001 in full. */
export const DECISION: Decision = {
  decision: "approve",
  payout: 420,
  reason:
    "The airline canceled the flight for a crew problem, and the costs are within the trip delay maximum.",
  policy_section: "3. Trip Delay",
  decided_at: "2026-12-04T15:30:00+00:00",
};

/** An approval of $1,250.00, over the limit, so it waits for sign-off. */
export const LARGE: Decision = { ...DECISION, payout: 1250 };

/** Dana Whitfield's sign-off of a large approval. */
export const SIGN_OFF: SignOff = {
  handler_id: "HND-01",
  handler_name: "Dana Whitfield",
  signed_off_at: "2026-12-04T16:00:00+00:00",
};

/** A payment of the given amount, authorized by the given person. */
export function payment(amount: number, by: string, name: string): Payment {
  return {
    amount,
    authorized_by: by,
    authorized_by_name: name,
    paid_at: "2026-12-04T16:30:00+00:00",
  };
}

/** The claims handlers, as GET /api/handlers gives them. */
export const HANDLERS: Handler[] = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    can_approve_over_limit: true,
  },
  {
    handler_id: "HND-02",
    name: "Marcus Oyelaran",
    role: "Claims Handler",
    can_approve_over_limit: true,
  },
  {
    handler_id: "HND-03",
    name: "Priya Raman",
    role: "Claims Handler",
    can_approve_over_limit: true,
  },
];

function step(
  stepId: number,
  kind: StepKind,
  detail: string,
  createdAt: string,
): Step {
  return {
    step_id: stepId,
    claim_id: "CLM-1001",
    thread_id: "CLM-1001-40367f59",
    kind,
    detail,
    created_at: createdAt,
  };
}

/** Steps from a live run on CLM-1001, shortened. */
export const STEPS: Step[] = [
  step(1, "note", "Run CLM-1001-40367f59 started", "2026-12-05T05:37:34+00:00"),
  step(2, "tool_call", "get_claim {}", "2026-12-05T05:37:35+00:00"),
  step(
    3,
    "tool_result",
    'get_claim: {"claim_id":"CLM-1001","status":"in_progress"}',
    "2026-12-05T05:37:35+00:00",
  ),
  step(
    4,
    "tool_call",
    'read_section {"document": "policy_wording", "section": 3}',
    "2026-12-05T05:37:37+00:00",
  ),
  step(5, "read", "Policy wording 3. Trip Delay", "2026-12-05T05:37:37+00:00"),
  step(
    6,
    "reply",
    "Approved and paid $420 for the trip delay costs under Section 3.",
    "2026-12-05T05:37:40+00:00",
  ),
];

/** The agent's closing note, the last step of every run. */
export const RUN_ENDED: Step = step(
  7,
  "note",
  "Run CLM-1001-40367f59 ended",
  "2026-12-05T05:37:41+00:00",
);

function todo(position: number, content: string, status: TodoStatus): Todo {
  return { position, content, status };
}

/** A run of the queue agent part way through, with an item in each status. */
export const RUN: Run = {
  run_id: "run-3f9c2a1b",
  cap: 5,
  started_at: "2026-12-07T09:00:00+00:00",
  ended_at: null,
  summary: null,
  todos: [
    todo(1, "CLM-1001: trip delay, $420.00 claimed", "done"),
    todo(
      2,
      "CLM-1008: trip cancellation, $2,440.00 claimed",
      "left_for_handler",
    ),
    todo(3, "CLM-1011: baggage, $1,510.00 claimed", "in_progress"),
    todo(4, "CLM-1018: baggage delay, $260.00 claimed", "to_do"),
  ],
};

/** The same run once it has ended, with its summary. */
export const ENDED_RUN: Run = {
  ...RUN,
  ended_at: "2026-12-07T09:12:00+00:00",
  summary:
    "Worked 4 claims: 3 approved and paid, $1,190.00 in all. CLM-1008 failed twice and is left for a handler.",
  todos: RUN.todos.map((item) =>
    item.status === "left_for_handler" ? item : { ...item, status: "done" },
  ),
};

/** Two failed runs, which leave a claim for a handler. */
export const FAILED_RUNS: FailedRun[] = [
  {
    thread_id: "CLM-1001-1a2b3c4d",
    reason: "The run ended without a decision",
    failed_at: "2026-12-07T09:01:00+00:00",
  },
  {
    thread_id: "CLM-1001-5e6f7a8b",
    reason: "The run failed with ReadTimeout: The read operation timed out",
    failed_at: "2026-12-07T09:05:00+00:00",
  },
];

/** CLM-1001's policy: UnderCover Premium with no add-ons. */
export const POLICY: Policy = {
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  plan: "premium",
  add_ons: [],
  purchased_on: "2026-04-22",
  sold_through: "Meridian Air checkout",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
  status: "active",
  plan_limits: {
    plan: "premium",
    name: "UnderCover Premium",
    trip_cancellation_max: 5000,
    trip_delay_waiting_hours: 6,
    trip_delay_max: 800,
    baggage_delay_waiting_hours: 12,
    baggage_delay_max: 300,
    baggage_max: 1500,
    per_item_limit: 300,
    passport_max: 250,
    emergency_medical_max: 100000,
    deductible: 50,
  },
  add_on_details: [],
  deductible_applies_to: ["baggage", "emergency_medical"],
};

/** The Electronics Plus add-on, as CLM-1021's policy has it. */
export const ELECTRONICS_PLUS: AddOn = {
  add_on: "electronics_plus",
  name: "Electronics Plus",
  effect: "Raises the per-item limit for electronics to the amount below.",
  electronics_per_item_limit: 1200,
};

/** An add-on that leaves the electronics limit as it is. */
export const ADVENTURE_SPORTS: AddOn = {
  add_on: "adventure_sports",
  name: "Adventure Sports",
  effect:
    "Covers injuries from the adventure sports listed in the policy wording.",
  electronics_per_item_limit: null,
};

/** Maya Patel's one previous claim. */
export const HISTORY: ClaimHistory = {
  customer_id: "CUS-3001",
  previous_claims: [
    {
      claim_id: "CLM-0412",
      filed_on: "2024-08-19",
      incident_date: "2024-08-09",
      claim_type: "baggage_delay",
      summary: "Checked bag arrived 30 hours late in Lisbon",
      outcome: "approved",
      amount_paid: 140,
    },
  ],
};

/** A claim's row in the queue, as GET /api/claims gives it. */
export function summaryOf(claim: Claim): ClaimSummary {
  return {
    claim_id: claim.claim_id,
    submitted_on: claim.submitted_on,
    customer_name: claim.customer_name,
    claim_type: claim.claim_type,
    amount_claimed: claim.amount_claimed,
    status: claim.status,
    decision: claim.decision?.decision ?? null,
    payout: claim.decision?.payout ?? null,
    payment: claim.payment_state,
  };
}

/** The responses the claim page loads for a claim, with no steps yet. */
export function claimRoutes(
  claim: Claim,
  policy: Policy = POLICY,
  history: ClaimHistory = HISTORY,
): Record<string, unknown> {
  return {
    [`/api/claims/${claim.claim_id}`]: claim,
    [`/api/claims/${claim.claim_id}/steps`]: [],
    [`/api/policies/${policy.policy_id}`]: policy,
    [`/api/customers/${history.customer_id}/history`]: history,
    "/api/handlers": HANDLERS,
  };
}

/**
 * Stubs fetch to answer each route in routes, and others with 404.
 *
 * A route is a path for a GET, or "POST " and the path. Its value is sent
 * as JSON, or as it is when it's a Response. Routes changed after the call
 * answer from then on.
 */
export function serve(routes: Record<string, unknown>) {
  const fetchMock = vi.fn((path: string, init?: RequestInit) => {
    const body = routes[init?.method === "POST" ? `POST ${path}` : path];
    if (body instanceof Response) {
      return Promise.resolve(body.clone());
    }
    return Promise.resolve(
      body === undefined
        ? new Response(null, { status: 404 })
        : Response.json(body),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
