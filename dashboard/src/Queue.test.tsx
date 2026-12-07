import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ClaimSummary } from "./api";
import { Queue } from "./Queue";
import { DEFAULT_VIEW } from "./queueView";
import { CLAIM, RUN, serve, summaryOf } from "./testData";

const NO_RUN = { "/api/runs/current": null };

const DOWN =
  "The backend isn't responding. The queue will update when it's back.";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** CLM-1001's row in the queue, with another ID and the given changes. */
function row(claimId: string, changes: Partial<ClaimSummary>): ClaimSummary {
  return { ...summaryOf(CLAIM), claim_id: claimId, ...changes };
}

/** A queue with every state, decision and payment, not in claim ID order. */
const QUEUE: ClaimSummary[] = [
  row("CLM-1001", {
    status: "decided",
    decision: "approve",
    payout: 420,
    payment: "paid",
  }),
  row("CLM-1008", {
    amount_claimed: 1250,
    status: "decided",
    decision: "approve",
    payout: 1250,
    payment: "to_confirm",
  }),
  row("CLM-1011", {
    amount_claimed: 1250,
    status: "waiting_for_signoff",
    decision: "approve",
    payout: 1250,
  }),
  row("CLM-1004", { status: "decided", decision: "decline", payout: 0 }),
  row("CLM-1005", { status: "decided", decision: "refer", payout: 0 }),
  row("CLM-1002", { status: "in_progress" }),
  row("CLM-1006", { status: "waiting" }),
  row("CLM-1020", { status: "waiting" }),
  row("CLM-1007", { status: "left_for_handler" }),
];

/** Renders the queue with the backend serving QUEUE, and waits for it. */
async function renderQueue() {
  serve({ "/api/claims": QUEUE, ...NO_RUN });
  render(<Queue view={DEFAULT_VIEW} />);
  await screen.findByRole("table");
}

/** The row for a claim. */
function rowOf(claimId: string): HTMLElement {
  return screen.getByRole("row", { name: new RegExp(`^${claimId} `) });
}

/** The text in each cell of a claim's row. */
function cellsOf(claimId: string): (string | null)[] {
  return within(rowOf(claimId))
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
}

/** A claim's status, decision, payout and payment, as the queue shows them. */
function stateOf(claimId: string): (string | null)[] {
  return cellsOf(claimId).slice(5);
}

/** Makes every call to the backend fail, as when it isn't running. */
function backendDown() {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
  );
}

it("lists the claims in the backend's order, each linking to its page", async () => {
  await renderQueue();
  const links = screen.getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual(
    QUEUE.map((claim) => claim.claim_id),
  );
  expect(links[0]?.getAttribute("href")).toBe("#/claims/CLM-1001");
});

it("counts the claims in each state", async () => {
  await renderQueue();
  const counts = screen.getByRole("region", { name: "Claims in each state" });
  expect(Array.from(counts.children, (count) => count.textContent)).toEqual([
    "Waiting 2",
    "In progress 1",
    "Waiting for sign-off 1",
    "Decided 4",
    "Left for a handler 1",
  ]);
});

it("shows each claim's details, decision, payout and payment", async () => {
  await renderQueue();
  expect(cellsOf("CLM-1001")).toEqual([
    "CLM-1001",
    "Jun 24, 2026",
    "Maya Patel",
    "Trip delay",
    "$420.00",
    "Decided",
    "Approved",
    "$420.00",
    "Paid",
  ]);
  expect(stateOf("CLM-1008")).toEqual([
    "Decided",
    "Approved",
    "$1,250.00",
    "To confirm",
  ]);
  expect(stateOf("CLM-1011")).toEqual([
    "Waiting for sign-off",
    "Approved",
    "$1,250.00",
    "",
  ]);
  expect(stateOf("CLM-1004")).toEqual(["Decided", "Declined", "$0.00", ""]);
  expect(stateOf("CLM-1005")).toEqual(["Decided", "Referred", "$0.00", ""]);
  expect(stateOf("CLM-1002")).toEqual(["In progress", "", "", ""]);
  expect(stateOf("CLM-1006")).toEqual(["Waiting", "", "", ""]);
  expect(stateOf("CLM-1007")).toEqual(["Left for a handler", "", "", ""]);
});

it.each([
  ["CLM-1006", "Waiting", "badge badge-waiting"],
  ["CLM-1002", "In progress", "badge badge-in_progress"],
  ["CLM-1011", "Waiting for sign-off", "badge badge-waiting_for_signoff"],
  ["CLM-1001", "Decided", "badge badge-decided"],
  ["CLM-1001", "Approved", "badge badge-approve"],
  ["CLM-1005", "Referred", "badge badge-refer"],
  ["CLM-1004", "Declined", "badge badge-decline"],
  ["CLM-1008", "To confirm", "badge badge-to_confirm"],
  ["CLM-1007", "Left for a handler", "badge badge-left_for_handler"],
  ["CLM-1001", "Paid", ""],
])("styles %s's %s as %j", async (claimId, text, className) => {
  await renderQueue();
  expect(within(rowOf(claimId)).getByText(text).className).toBe(className);
});

it("shows the agent's current run between the counts and the claims", async () => {
  await renderQueue();
  const regions = screen
    .getAllByRole("region")
    .map((region) => region.getAttribute("aria-label") ?? region.textContent);
  expect(regions[0]).toBe("Claims in each state");
  expect(regions[1]).toMatch(/^Current run/);
  expect(regions[2]).toBe("Claims");
  expect(screen.getByText("The agent hasn't run the queue yet.")).toBeDefined();
});

it("refreshes the claims and the current run every 5 seconds until it closes", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  serve({ "/api/claims": [row("CLM-1002", { status: "waiting" })], ...NO_RUN });
  const { unmount } = render(<Queue view={DEFAULT_VIEW} />);
  await screen.findByRole("table");

  const refreshed = serve({
    "/api/claims": [row("CLM-1002", { status: "in_progress" })],
    "/api/runs/current": RUN,
  });
  await act(() => vi.advanceTimersByTimeAsync(4999));
  expect(refreshed).not.toHaveBeenCalled();
  await act(() => vi.advanceTimersByTimeAsync(1));
  expect(refreshed.mock.calls.map(([path]) => path)).toEqual([
    "/api/claims",
    "/api/runs/current",
  ]);
  await waitFor(() => {
    expect(stateOf("CLM-1002")).toEqual(["In progress", "", "", ""]);
  });
  expect(
    within(screen.getByRole("list", { name: "To-do list" })).getAllByRole(
      "listitem",
    ),
  ).toHaveLength(RUN.todos.length);

  unmount();
  await vi.advanceTimersByTimeAsync(10000);
  expect(refreshed).toHaveBeenCalledTimes(2);
});

it("shows an alert while the backend is down, and keeps the last queue", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  backendDown();
  render(<Queue view={DEFAULT_VIEW} />);
  expect((await screen.findByRole("alert")).textContent).toBe(DOWN);
  expect(screen.getByText("Loading the queue…")).toBeDefined();

  serve({ "/api/claims": QUEUE, ...NO_RUN });
  await act(() => vi.advanceTimersByTimeAsync(5000));
  await waitFor(() => {
    expect(screen.queryByRole("alert")).toBeNull();
  });
  expect(screen.getAllByRole("link")).toHaveLength(QUEUE.length);

  backendDown();
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect((await screen.findByRole("alert")).textContent).toBe(DOWN);
  expect(screen.getAllByRole("link")).toHaveLength(QUEUE.length);
});
