import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim, Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import {
  factsIn,
  panel,
  panelTitles,
  renderClaim,
  type Fact,
} from "./claimPageQueries";
import { dateTime } from "./format";
import {
  CLAIM,
  DECISION,
  ELECTRONICS_PLUS,
  LARGE,
  POLICY,
  RUN_ENDED,
  SIGN_OFF,
  STEPS,
  claimRoutes,
  payment,
  serve,
} from "./testData";

const CLAIM_PATH = "/api/claims/CLM-1001";
const STEPS_PATH = "/api/claims/CLM-1001/steps";
const DOWN =
  "The backend isn't responding. The claim will update when it's back.";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** The text of each cell in each row of a panel's table, after the header. */
function tableIn(title: string): (string | null)[][] {
  return within(panel(title))
    .getAllByRole("row")
    .slice(1)
    .map((row) => Array.from(row.children, (cell) => cell.textContent));
}

/** How many steps the Agent steps panel lists. */
function stepCount(): number {
  return within(panel("Agent steps")).queryAllByRole("listitem").length;
}

/** Runs the 2-second refresh timer, with fetch answering from the routes. */
async function refresh() {
  await act(() => vi.advanceTimersByTimeAsync(2000));
}

it("shows a claim in full before it's decided", async () => {
  serve(claimRoutes(CLAIM));
  render(<ClaimPage claimId="CLM-1001" />);
  expect(screen.getByText("Loading CLM-1001…")).toBeDefined();
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });

  expect(
    screen
      .getByRole("link", { name: "← Back to the queue" })
      .getAttribute("href"),
  ).toBe("#/");
  expect(screen.getByText("Waiting", { selector: ".badge" }).className).toBe(
    "badge badge-waiting",
  );
  expect(screen.getByText(CLAIM.summary)).toBeDefined();
  expect(panelTitles()).toEqual([
    "Claim",
    "Policy",
    "Story",
    "Items",
    "Documents",
    "Previous claims",
    "Agent steps",
  ]);
  expect(factsIn("Claim")).toEqual([
    ["Customer", "Maya Patel"],
    ["Type", "Trip delay"],
    ["Submitted", "Jun 24, 2026"],
    ["Incident", "Jun 18, 2026, Rome, Italy"],
    ["Amount claimed", "$420.00"],
  ]);
  expect(factsIn("Policy")).toEqual([
    ["Policy", "POL-2001"],
    ["Plan", "UnderCover Premium"],
    ["Add-ons", "None"],
    ["Bought", "Apr 22, 2026"],
    ["Trip", "Rome, Italy, Jun 10, 2026 to Jun 18, 2026"],
    ["Trip cost", "$3,100.00"],
    ["Travelers", "Maya Patel"],
    ["Waiting period", "6 hours"],
    ["Trip delay maximum", "$800.00"],
  ]);
  expect(within(panel("Story")).getByText(CLAIM.story)).toBeDefined();
  expect(tableIn("Items")).toEqual([
    ["Airport hotel, one night", "Accommodation", "$245.00"],
    ["Dinner and breakfast", "Meals", "$95.00"],
    ["Taxis between the airport and the hotel", "Transport", "$80.00"],
    ["Total claimed", "$420.00"],
  ]);
  const documents = within(panel("Documents"));
  expect(documents.getByText("Meridian Air cancellation notice")).toBeDefined();
  expect(documents.getByText("Carrier report")).toBeDefined();
  expect(documents.getByText(/^Flight MA 611 Rome FCO/)).toBeDefined();
  expect(documents.getByText("Hotel receipt")).toBeDefined();
  expect(tableIn("Previous claims")).toEqual([
    [
      "CLM-0412",
      "Aug 19, 2024",
      "Baggage delay",
      "Checked bag arrived 30 hours late in Lisbon",
      "Approved",
      "$140.00",
    ],
  ]);
});

it("says so when the customer has no previous claims", async () => {
  serve({
    ...claimRoutes(CLAIM),
    "/api/customers/CUS-3001/history": {
      customer_id: "CUS-3001",
      previous_claims: [],
    },
  });
  render(<ClaimPage claimId="CLM-1001" />);
  expect(await screen.findByText("No previous claims.")).toBeDefined();
});

it("shows the decision at the top once the claim is decided", async () => {
  await renderClaim({
    ...CLAIM,
    status: "decided",
    decision: DECISION,
    payment: payment(420, "agent", "UnderCover Agent"),
    payment_state: "paid",
  });
  expect(screen.getByText("Decided", { selector: ".badge" }).className).toBe(
    "badge badge-decided",
  );
  expect(panelTitles()[0]).toBe("Decision");
  expect(screen.getByText("Approved", { selector: ".badge" }).className).toBe(
    "badge badge-approve",
  );
  expect(factsIn("Decision")).toEqual([
    ["Decision", "Approved"],
    ["Payout", "$420.00"],
    ["Reason", DECISION.reason],
    ["Policy section", "3. Trip Delay"],
    ["Sections read", "None"],
    ["Decided", dateTime(DECISION.decided_at)],
    ["Paid", `$420.00, ${dateTime("2026-12-04T16:30:00+00:00")}`],
    ["Authorized by", "the UnderCover Agent"],
  ]);
});

it.each<[string, Partial<Claim>, Fact[]]>([
  [
    "approved and not paid yet",
    { status: "decided", decision: DECISION },
    [["Payment", "Not paid yet"]],
  ],
  [
    "waiting for sign-off",
    { status: "waiting_for_signoff", decision: LARGE },
    [["Sign-off", "Waiting for a handler to sign off the payout"]],
  ],
  [
    "signed off, with the payment to confirm",
    {
      status: "decided",
      decision: LARGE,
      sign_off: SIGN_OFF,
      payment_state: "to_confirm",
    },
    [
      ["Signed off by", `Dana Whitfield, ${dateTime(SIGN_OFF.signed_off_at)}`],
      ["Payment", "To confirm"],
    ],
  ],
  [
    "signed off and paid",
    {
      status: "decided",
      decision: LARGE,
      sign_off: SIGN_OFF,
      payment: payment(1250, "HND-02", "Marcus Oyelaran"),
      payment_state: "paid",
    },
    [
      ["Signed off by", `Dana Whitfield, ${dateTime(SIGN_OFF.signed_off_at)}`],
      ["Paid", `$1,250.00, ${dateTime("2026-12-04T16:30:00+00:00")}`],
      ["Authorized by", "Marcus Oyelaran"],
    ],
  ],
  [
    "declined",
    {
      status: "decided",
      decision: { ...DECISION, decision: "decline", payout: 0 },
    },
    [],
  ],
  [
    "referred",
    {
      status: "decided",
      decision: { ...DECISION, decision: "refer", payout: 0 },
    },
    [],
  ],
])("shows the sign-off and payment of a claim %s", async (_, changes, rows) => {
  await renderClaim({ ...CLAIM, ...changes });
  expect(factsIn("Decision").slice(6)).toEqual(rows);
});

it("updates the page from a handler's sign-off", async () => {
  const waiting: Claim = {
    ...CLAIM,
    status: "waiting_for_signoff",
    decision: LARGE,
  };
  serve({
    ...claimRoutes(waiting),
    [`POST ${CLAIM_PATH}/sign-off`]: {
      ...waiting,
      status: "decided",
      sign_off: SIGN_OFF,
      payment_state: "to_confirm",
    },
  });
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("option", { name: "Dana Whitfield" });
  fireEvent.change(screen.getByLabelText("Handler"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign off" }));

  expect(
    await screen.findByRole("button", { name: "Confirm payment of $1,250.00" }),
  ).toBeDefined();
  expect(screen.getByText("Decided", { selector: ".badge" })).toBeDefined();
  expect(factsIn("Decision").slice(6)).toEqual([
    ["Signed off by", `Dana Whitfield, ${dateTime(SIGN_OFF.signed_off_at)}`],
    ["Payment", "To confirm"],
  ]);
});

it("lists the agent's steps in the last panel", async () => {
  serve({ ...claimRoutes(CLAIM), [STEPS_PATH]: STEPS });
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });
  expect(panelTitles().at(-1)).toBe("Agent steps");
  expect(stepCount()).toBe(STEPS.length);
});

it("refreshes the claim and its steps every 2 seconds until the agent's run ends", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const routes = claimRoutes(CLAIM);
  const fetchMock = serve(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });
  expect(stepCount()).toBe(0);

  const loaded = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(1999));
  expect(fetchMock).toHaveBeenCalledTimes(loaded);
  Object.assign(routes, {
    [CLAIM_PATH]: { ...CLAIM, status: "in_progress" },
    [STEPS_PATH]: STEPS.slice(0, 2),
  });
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(fetchMock.mock.calls.slice(loaded).map(([path]) => path)).toEqual([
    CLAIM_PATH,
    STEPS_PATH,
  ]);
  await waitFor(() => {
    expect(stepCount()).toBe(2);
  });
  expect(screen.getByText("In progress", { selector: ".badge" })).toBeDefined();

  // Decided, but the agent's run goes on: it pays the claim, then replies.
  const decided: Claim = { ...CLAIM, status: "decided", decision: DECISION };
  Object.assign(routes, {
    [CLAIM_PATH]: decided,
    [STEPS_PATH]: STEPS.slice(0, 3),
  });
  await refresh();
  await screen.findByRole("region", { name: "Decision" });
  expect(factsIn("Decision")).toContainEqual(["Payment", "Not paid yet"]);

  Object.assign(routes, {
    [CLAIM_PATH]: {
      ...decided,
      payment: payment(420, "agent", "UnderCover Agent"),
      payment_state: "paid",
    },
    [STEPS_PATH]: STEPS,
  });
  await refresh();
  await waitFor(() => {
    expect(factsIn("Decision")).toContainEqual([
      "Authorized by",
      "the UnderCover Agent",
    ]);
  });
  expect(stepCount()).toBe(STEPS.length);

  // The reply isn't the end of the run. The closing note is.
  Object.assign(routes, { [STEPS_PATH]: [...STEPS, RUN_ENDED] });
  await refresh();
  await waitFor(() => {
    expect(stepCount()).toBe(STEPS.length + 1);
  });

  const ended = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(fetchMock).toHaveBeenCalledTimes(ended);
});

it("keeps refreshing past a failed run's release note, until its closing note", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const releaseNote: Step = {
    ...RUN_ENDED,
    detail:
      "The run ended without a decision. The claim has failed twice, so it is left for a handler.",
  };
  const routes = {
    ...claimRoutes({ ...CLAIM, status: "left_for_handler" }),
    [STEPS_PATH]: [...STEPS.slice(0, 3), releaseNote],
  };
  const fetchMock = serve(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });

  const loaded = fetchMock.mock.calls.length;
  await refresh();
  expect(fetchMock.mock.calls.length).toBeGreaterThan(loaded);

  Object.assign(routes, {
    [STEPS_PATH]: [
      ...STEPS.slice(0, 3),
      releaseNote,
      { ...RUN_ENDED, step_id: 8 },
    ],
  });
  await refresh();
  await waitFor(() => {
    expect(stepCount()).toBe(5);
  });

  const ended = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(fetchMock).toHaveBeenCalledTimes(ended);
});

it.each<[string, Partial<Claim>, Step[]]>([
  [
    "waiting for sign-off once the agent's run has ended",
    { status: "waiting_for_signoff", decision: LARGE },
    [...STEPS, RUN_ENDED],
  ],
  [
    "decided once the agent's run has ended",
    { status: "decided", decision: DECISION },
    [...STEPS, RUN_ENDED],
  ],
  ["decided with no steps", { status: "decided", decision: DECISION }, []],
])("doesn't refresh a claim %s", async (_, changes, steps) => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const fetchMock = serve({
    ...claimRoutes({ ...CLAIM, ...changes }),
    [STEPS_PATH]: steps,
  });
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("region", { name: "Decision" });

  const loaded = fetchMock.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(fetchMock).toHaveBeenCalledTimes(loaded);
});

it("stops refreshing when the page closes", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const fetchMock = serve(claimRoutes(CLAIM));
  const { unmount } = render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });

  unmount();
  const loaded = fetchMock.mock.calls.length;
  await vi.advanceTimersByTimeAsync(10000);
  expect(fetchMock).toHaveBeenCalledTimes(loaded);
});

it("shows an alert while the backend is down, and keeps the claim", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  const routes = claimRoutes(CLAIM);
  serve(routes);
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });

  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
  );
  await refresh();
  expect((await screen.findByRole("alert")).textContent).toBe(DOWN);
  expect(panelTitles()).toContain("Story");

  serve({ ...routes, [CLAIM_PATH]: { ...CLAIM, status: "in_progress" } });
  await refresh();
  await waitFor(() => {
    expect(screen.queryByRole("alert")).toBeNull();
  });
  expect(screen.getByText("In progress", { selector: ".badge" })).toBeDefined();
});

it.each<[string, Fact[]]>([
  [
    "trip_cancellation",
    [["Cancellation and interruption maximum", "$5,000.00"]],
  ],
  [
    "trip_interruption",
    [["Cancellation and interruption maximum", "$5,000.00"]],
  ],
  [
    "trip_delay",
    [
      ["Waiting period", "6 hours"],
      ["Trip delay maximum", "$800.00"],
    ],
  ],
  [
    "baggage_delay",
    [
      ["Waiting period", "12 hours"],
      ["Baggage delay maximum", "$300.00"],
    ],
  ],
  [
    "baggage",
    [
      ["Baggage maximum", "$1,500.00"],
      ["Per-item limit", "$300.00"],
      ["Deductible", "$50.00"],
    ],
  ],
  ["passport", [["Passport maximum", "$250.00"]]],
  [
    "emergency_medical",
    [
      ["Emergency medical maximum", "$100,000.00"],
      ["Deductible", "$50.00"],
    ],
  ],
])("shows the plan's limits for a %s claim", async (claimType, rows) => {
  await renderClaim({ ...CLAIM, claim_type: claimType });
  expect(factsIn("Policy").slice(7)).toEqual(rows);
});

it("shows Electronics Plus and its limit on a baggage claim", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["electronics_plus"],
    add_on_details: [ELECTRONICS_PLUS],
  };
  await renderClaim({ ...CLAIM, claim_type: "baggage" }, policy);
  const facts = factsIn("Policy");
  expect(facts[2]).toEqual(["Add-ons", "Electronics Plus"]);
  expect(facts.slice(7)).toEqual([
    ["Baggage maximum", "$1,500.00"],
    ["Per-item limit", "$300.00"],
    ["Electronics per-item limit", "$1,200.00"],
    ["Deductible", "$50.00"],
  ]);
});

it("leaves out the electronics limit on other claims", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["electronics_plus"],
    add_on_details: [ELECTRONICS_PLUS],
  };
  await renderClaim(CLAIM, policy);
  expect(factsIn("Policy").slice(7)).toEqual([
    ["Waiting period", "6 hours"],
    ["Trip delay maximum", "$800.00"],
  ]);
});

it("says there's no such claim when the backend answers 404", async () => {
  serve({});
  render(<ClaimPage claimId="CLM-9999" />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "There's no claim CLM-9999.",
  );
  expect(
    screen.getByRole("link", { name: "← Back to the queue" }),
  ).toBeDefined();
});

it.each([
  ["answers 500", () => Promise.resolve(new Response(null, { status: 500 }))],
  ["isn't running", () => Promise.reject(new TypeError("Failed to fetch"))],
])(
  "says the claim couldn't be loaded when the backend %s",
  async (_, answer) => {
    vi.stubGlobal("fetch", vi.fn(answer));
    render(<ClaimPage claimId="CLM-1001" />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "The claim couldn't be loaded. Check that the backend is running.",
    );
  },
);
