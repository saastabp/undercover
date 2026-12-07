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
import type { ClaimSummary, Status } from "./api";
import { App } from "./App";
import { CLAIM, claimRoutes, serve, summaryOf } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.location.hash = "";
});

/** Claims CLM-1001 onward, in one state. */
function claims(count: number, status: Status, from = 1001): ClaimSummary[] {
  return Array.from({ length: count }, (_, index) => ({
    ...summaryOf(CLAIM),
    claim_id: `CLM-${String(from + index)}`,
    status,
  }));
}

/** 25 claims: 20 waiting, then 5 decided. */
const QUEUE = [...claims(20, "waiting"), ...claims(5, "decided", 1021)];

/** The IDs of claims, from CLM-1001 onward, for the places given, counted from 1. */
function idsFrom(first: number, last: number): string[] {
  return QUEUE.slice(first - 1, last).map((claim) => claim.claim_id);
}

/** Renders the dashboard at an address, with the backend serving a queue, and waits for the list. */
async function renderQueueAt(hash: string, queue = QUEUE) {
  window.location.hash = hash;
  serve({
    "/api/claims": queue,
    "/api/runs/current": null,
    ...claimRoutes(CLAIM),
  });
  render(<App />);
  await screen.findByRole("region", { name: "Claims" });
}

/** The IDs of the claims the list shows. */
function shownIds(): (string | null)[] {
  return within(screen.getByRole("table"))
    .getAllByRole("link")
    .map((link) => link.textContent);
}

/** A state's count, such as Waiting 20. */
function count(state: string): HTMLElement {
  return screen.getByRole("button", { name: new RegExp(`^${state} \\d+$`) });
}

function pager() {
  return within(screen.getByRole("navigation", { name: "Pages" }));
}

function turn(name: "Prev" | "Next"): HTMLElement {
  return pager().getByRole("button", { name });
}

/** Whether Prev or Next is marked as having no page that way. */
function unavailable(name: "Prev" | "Next"): boolean {
  return turn(name).getAttribute("aria-disabled") === "true";
}

it("filters the list to the count chosen, until it's chosen again or Show all claims", async () => {
  await renderQueueAt("#/");
  expect(count("Waiting").getAttribute("aria-pressed")).toBe("false");

  fireEvent.click(count("Waiting"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(1, 20));
  });
  expect(window.location.hash).toBe("#/?state=waiting");
  expect(count("Waiting").getAttribute("aria-pressed")).toBe("true");
  expect(count("Decided").getAttribute("aria-pressed")).toBe("false");
  expect(screen.getByText("Waiting: 20 claims")).toBeDefined();

  fireEvent.click(screen.getByRole("button", { name: "Show all claims" }));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(1, 25));
  });
  expect(count("Waiting").getAttribute("aria-pressed")).toBe("false");
  expect(screen.queryByText(/^Waiting: /)).toBeNull();

  fireEvent.click(count("Decided"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(21, 25));
  });
  expect(screen.getByText("Decided: 5 claims")).toBeDefined();
  fireEvent.click(count("Decided"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(1, 25));
  });
});

it("counts every claim whatever the filter, and says when a filter matches none", async () => {
  await renderQueueAt("#/?state=in_progress");
  const counts = screen.getByRole("region", { name: "Claims in each state" });
  expect(Array.from(counts.children, (each) => each.textContent)).toEqual([
    "Waiting 20",
    "In progress 0",
    "Waiting for sign-off 0",
    "Decided 5",
    "Left for a handler 0",
  ]);
  expect(screen.getByText("No claims are in progress.")).toBeDefined();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull();
});

it("says one claim, not one claims", async () => {
  await renderQueueAt("#/?state=decided", claims(1, "decided"));
  expect(screen.getByText("Decided: 1 claim")).toBeDefined();
});

it("says when the queue has no claims at all", async () => {
  await renderQueueAt("#/", []);
  expect(screen.getByText("There are no claims in the queue.")).toBeDefined();
  expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull();
});

it("shows 10 claims to a page, with Prev and Next", async () => {
  await renderQueueAt("#/?show=10");
  expect(shownIds()).toEqual(idsFrom(1, 10));
  expect(pager().getByText("Showing 1–10 of 25")).toBeDefined();
  expect(unavailable("Prev")).toBe(true);
  expect(unavailable("Next")).toBe(false);

  fireEvent.click(turn("Next"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(11, 20));
  });
  expect(window.location.hash).toBe("#/?show=10&page=2");
  expect(unavailable("Prev")).toBe(false);

  fireEvent.click(turn("Next"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(21, 25));
  });
  expect(pager().getByText("Showing 21–25 of 25")).toBeDefined();
  expect(unavailable("Next")).toBe(true);

  fireEvent.click(turn("Prev"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(11, 20));
  });
});

it("does nothing on a press of Prev on the first page, or Next on the last", async () => {
  await renderQueueAt("#/?show=10");
  fireEvent.click(turn("Prev"));
  expect(window.location.hash).toBe("#/?show=10");
  expect(shownIds()).toEqual(idsFrom(1, 10));

  window.location.hash = "#/?show=10&page=3";
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(21, 25));
  });
  fireEvent.click(turn("Next"));
  expect(window.location.hash).toBe("#/?show=10&page=3");
  expect(shownIds()).toEqual(idsFrom(21, 25));
});

it("shows all 25 on one page at 50 to a page, with Prev and Next both off", async () => {
  await renderQueueAt("#/?show=10&page=2");
  fireEvent.change(pager().getByRole("combobox"), { target: { value: "50" } });
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(1, 25));
  });
  expect(window.location.hash).toBe("#/?show=50");
  expect(pager().getByText("Showing 1–25 of 25")).toBeDefined();
  expect(unavailable("Prev")).toBe(true);
  expect(unavailable("Next")).toBe(true);
});

it("goes back to the first page when the filter or the page size changes", async () => {
  await renderQueueAt("#/?show=10&page=3");
  fireEvent.change(pager().getByRole("combobox"), { target: { value: "25" } });
  await waitFor(() => {
    expect(window.location.hash).toBe("#/");
  });

  window.location.hash = "#/?show=10&page=2";
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(11, 20));
  });
  fireEvent.click(count("Waiting"));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(1, 10));
  });
  expect(window.location.hash).toBe("#/?state=waiting&show=10");
});

it("keeps the filter through a refresh, and moves back to the last page when the one shown is gone", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  await renderQueueAt("#/?state=waiting&show=10&page=2");
  expect(shownIds()).toEqual(idsFrom(11, 20));

  // Twelve of the waiting claims are decided before the next refresh.
  serve({
    "/api/claims": [
      ...claims(12, "decided"),
      ...claims(8, "waiting", 1013),
      ...claims(5, "decided", 1021),
    ],
    "/api/runs/current": null,
  });
  await act(() => vi.advanceTimersByTimeAsync(5000));
  await waitFor(() => {
    expect(shownIds()).toEqual(idsFrom(13, 20));
  });
  expect(count("Waiting").getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText("Waiting: 8 claims")).toBeDefined();
  expect(pager().getByText("Showing 1–8 of 8")).toBeDefined();
  expect(unavailable("Prev")).toBe(true);
  expect(unavailable("Next")).toBe(true);
});
