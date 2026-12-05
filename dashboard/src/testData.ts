import { vi } from "vitest";
import type {
  AddOn,
  Claim,
  ClaimHistory,
  ClaimSummary,
  Decision,
  Policy,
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

/** The three responses the claim page loads for a claim. */
export function claimRoutes(
  claim: Claim,
  policy: Policy = POLICY,
  history: ClaimHistory = HISTORY,
): Record<string, unknown> {
  return {
    [`/api/claims/${claim.claim_id}`]: claim,
    [`/api/policies/${policy.policy_id}`]: policy,
    [`/api/customers/${history.customer_id}/history`]: history,
  };
}

/** Stubs fetch to answer each path in routes with its JSON, and others with 404. */
export function serve(routes: Record<string, unknown>) {
  const fetchMock = vi.fn((path: string) => {
    const body = routes[path];
    return Promise.resolve(
      body === undefined
        ? new Response(null, { status: 404 })
        : Response.json(body),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
