import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { dateTime, time } from "./format";
import { Steps } from "./Steps";
import { STEPS } from "./testData";

afterEach(cleanup);

/** Each step's kind, time and detail, as the list shows them. */
function shown(): (string | null | undefined)[][] {
  return screen
    .getAllByRole("listitem")
    .map((item) => [
      item.querySelector(".step-kind")?.textContent,
      item.querySelector("time")?.textContent,
      item.querySelector(".step-detail")?.textContent,
    ]);
}

it("numbers the agent's steps in order, each with its kind, time and detail", () => {
  render(<Steps steps={STEPS} />);
  expect(screen.getByRole("list").tagName).toBe("OL");
  expect(shown()).toEqual([
    [
      "Note",
      time("2026-12-05T05:37:34+00:00"),
      "Run CLM-1001-40367f59 started",
    ],
    ["Tool call", time("2026-12-05T05:37:35+00:00"), "get_claim {}"],
    [
      "Tool result",
      time("2026-12-05T05:37:35+00:00"),
      'get_claim: {"claim_id":"CLM-1001","status":"in_progress"}',
    ],
    [
      "Tool call",
      time("2026-12-05T05:37:37+00:00"),
      'read_section {"document": "policy_wording", "section": 3}',
    ],
    ["Read", time("2026-12-05T05:37:37+00:00"), "Policy wording 3. Trip Delay"],
    [
      "Reply",
      time("2026-12-05T05:37:40+00:00"),
      "Approved and paid $420 for the trip delay costs under Section 3.",
    ],
  ]);
});

it("gives each step's full date and time to hover and to screen readers", () => {
  render(<Steps steps={STEPS} />);
  const first = screen.getAllByRole("listitem")[0].querySelector("time");
  expect(first?.getAttribute("datetime")).toBe("2026-12-05T05:37:34+00:00");
  expect(first?.title).toBe(dateTime("2026-12-05T05:37:34+00:00"));
});

it("says so when the agent hasn't worked on the claim", () => {
  render(<Steps steps={[]} />);
  expect(
    screen.getByText("The agent hasn't worked on this claim yet."),
  ).toBeDefined();
  expect(screen.queryByRole("list")).toBeNull();
});
