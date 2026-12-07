import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { dateTime } from "./format";
import { RunPanel } from "./RunPanel";
import { ENDED_RUN, RUN } from "./testData";

afterEach(cleanup);

/** The run panel. */
function panel(): HTMLElement {
  return screen.getByRole("region", { name: "Current run" });
}

/** Each to-do item's status and text, in order. */
function items(): [string | null, string | null][] {
  return within(screen.getByRole("list", { name: "To-do list" }))
    .getAllByRole("listitem")
    .map((item) => [
      item.querySelector(".badge")?.textContent ?? null,
      item.querySelector(".badge + span")?.textContent ?? null,
    ]);
}

it("says so before the agent has run the queue", () => {
  render(<RunPanel run={null} />);
  expect(panel().textContent).toBe(
    "Current runThe agent hasn't run the queue yet.",
  );
});

it("shows a running run's ID, start, cap and to-do list, with no summary yet", () => {
  render(<RunPanel run={RUN} />);
  const facts = panel().querySelector(".run-facts");
  expect([...(facts?.children ?? [])].map((fact) => fact.textContent)).toEqual([
    "run-3f9c2a1b",
    `Started ${dateTime(RUN.started_at)}`,
    "Up to 5 claims",
    "Running",
  ]);
  expect(items()).toEqual([
    ["Done", "CLM-1001: trip delay, $420.00 claimed"],
    ["Left for a handler", "CLM-1008: trip cancellation, $2,440.00 claimed"],
    ["In progress", "CLM-1011: baggage, $1,510.00 claimed"],
    ["To do", "CLM-1018: baggage delay, $260.00 claimed"],
  ]);
  expect(
    within(panel()).queryByRole("heading", { name: "Summary" }),
  ).toBeNull();
});

it.each([
  ["To do", "badge badge-to_do"],
  ["In progress", "badge badge-in_progress"],
  ["Done", "badge badge-done"],
  ["Left for a handler", "badge badge-left_for_handler"],
  ["Running", "badge badge-running"],
])("styles %s as %j", (text, className) => {
  render(<RunPanel run={RUN} />);
  expect(within(panel()).getByText(text).className).toBe(className);
});

it("shows an ended run's end time and summary", () => {
  render(<RunPanel run={ENDED_RUN} />);
  expect(within(panel()).queryByText("Running")).toBeNull();
  expect(
    within(panel()).getByText(`Ended ${dateTime("2026-12-07T09:12:00+00:00")}`),
  ).toBeDefined();
  expect(items().map(([status]) => status)).toEqual([
    "Done",
    "Left for a handler",
    "Done",
    "Done",
  ]);
  const summary = within(panel()).getByRole("heading", { name: "Summary" });
  expect(summary.nextElementSibling?.textContent).toBe(ENDED_RUN.summary);
});

it("says the agent is planning before it writes its to-do list", () => {
  render(<RunPanel run={{ ...RUN, cap: 1, todos: [] }} />);
  expect(within(panel()).getByText("Up to 1 claim")).toBeDefined();
  expect(
    within(panel()).getByText("The agent is planning the run."),
  ).toBeDefined();
  expect(screen.queryByRole("list")).toBeNull();
});

it("says so when a run ended with no to-do list", () => {
  render(<RunPanel run={{ ...ENDED_RUN, todos: [] }} />);
  expect(
    within(panel()).getByText("The run ended without a to-do list."),
  ).toBeDefined();
});
