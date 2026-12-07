import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Step } from "./api";
import { ClaimPage } from "./ClaimPage";
import {
  factsIn,
  panel,
  panelTitles,
  renderClaim,
} from "./ClaimPage.testUtils";
import { dateTime } from "./format";
import {
  CLAIM,
  DECISION,
  FAILED_RUNS,
  RUN_ENDED,
  STEPS,
  claimRoutes,
  serve,
} from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("lists the sections the deciding run read in the decision, each once", async () => {
  const earlierRun: Step = {
    ...RUN_ENDED,
    step_id: 0,
    thread_id: "CLM-1001-0a1b2c3d",
    kind: "read",
    detail: "Claims manual 9. Repeat claims",
  };
  const readAgain: Step = { ...STEPS[4], step_id: 8 };
  const manual: Step = {
    ...STEPS[4],
    step_id: 9,
    detail: "Claims manual 10. Meals without receipts",
  };
  serve({
    ...claimRoutes({ ...CLAIM, status: "decided", decision: DECISION }),
    "/api/claims/CLM-1001/steps": [
      earlierRun,
      ...STEPS,
      readAgain,
      manual,
      RUN_ENDED,
    ],
  });
  render(<ClaimPage claimId="CLM-1001" />);
  await screen.findByRole("region", { name: "Decision" });
  const sections = within(panel("Decision")).getAllByRole("listitem");
  expect(sections.map((section) => section.textContent)).toEqual([
    "Policy wording 3. Trip Delay",
    "Claims manual 10. Meals without receipts",
  ]);
  expect(factsIn("Decision")[4]).toEqual([
    "Sections read",
    "Policy wording 3. Trip DelayClaims manual 10. Meals without receipts",
  ]);
});

it("shows a claim left for a handler with its failed runs, and no decision", async () => {
  await renderClaim({
    ...CLAIM,
    status: "left_for_handler",
    failed_runs: FAILED_RUNS,
  });
  expect(panelTitles()[0]).toBe("Failed runs");
  expect(screen.queryByRole("region", { name: "Decision" })).toBeNull();
  const failed = panel("Failed runs");
  expect(failed.querySelector(".story")?.textContent).toBe(
    "The agent couldn't work this claim: its runs failed twice before a decision, so it's left for a handler to decide.",
  );
  const runs = within(failed).getAllByRole("listitem");
  expect(runs.map((run) => run.textContent)).toEqual([
    `${dateTime(FAILED_RUNS[0].failed_at)} CLM-1001-1a2b3c4dThe run ended without a decision`,
    `${dateTime(FAILED_RUNS[1].failed_at)} CLM-1001-5e6f7a8bThe run failed with ReadTimeout: The read operation timed out`,
  ]);
  expect(runs[0].querySelector("time")?.dateTime).toBe(
    FAILED_RUNS[0].failed_at,
  );
});

it("counts the failed runs rather than assuming two", async () => {
  const third = { ...FAILED_RUNS[1], thread_id: "CLM-1001-9c0d1e2f" };
  await renderClaim({
    ...CLAIM,
    status: "left_for_handler",
    failed_runs: [...FAILED_RUNS, third],
  });
  expect(panel("Failed runs").querySelector(".story")?.textContent).toBe(
    "The agent couldn't work this claim: its runs failed 3 times before a decision, so it's left for a handler to decide.",
  );
});

it("shows no failed runs panel for a claim that's back in the queue", async () => {
  await renderClaim({ ...CLAIM, failed_runs: FAILED_RUNS.slice(0, 1) });
  expect(screen.queryByRole("region", { name: "Failed runs" })).toBeNull();
});
