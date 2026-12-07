import { expect, test, type Page } from "@playwright/test";
import { SCREENS, panel, post, put, rowOf, sidewaysScrolling } from "./helpers";

const SEA_GREEN = "rgb(6, 214, 160)";
const MARIGOLD = "rgb(255, 193, 69)";
const CERULEAN = "rgb(17, 138, 178)";
const RASPBERRY = "rgb(239, 71, 111)";

/** The queue's 5-second refresh, with time to spare. */
const REFRESH = { timeout: 7000 };

/** Writes a run's to-do list in the queue agent's place. */
function writeTodos(page: Page, runId: string, items: [string, string][]) {
  return put(page, `/api/runs/${runId}/todos`, {
    todos: items.map(([content, status]) => ({ content, status })),
  });
}

/** Each to-do item's status and text, as the run panel shows them. */
function todoItems(page: Page) {
  return panel(page, "Current run").getByRole("listitem");
}

test("the queue page shows the run's to-do list filling in, being ticked off, then the summary, with no reload", async ({
  page,
}) => {
  await page.goto("/");
  const run = panel(page, "Current run");
  await expect(run).toContainText("The agent hasn't run the queue yet.");

  await post(page, "/api/runs", { run_id: "run-e2e-1", cap: 2 });
  await expect(run).toContainText("run-e2e-1", REFRESH);
  await expect(run).toContainText("Up to 2 claims");
  await expect(run.getByText("Running", { exact: true })).toHaveCSS(
    "background-color",
    MARIGOLD,
  );
  await expect(run).toContainText("The agent is planning the run.");

  await writeTodos(page, "run-e2e-1", [
    ["CLM-1009: baggage, $640.00 claimed", "in_progress"],
    ["CLM-1010: trip delay, $310.00 claimed", "to_do"],
  ]);
  await expect(todoItems(page)).toHaveText(
    [
      "In progress CLM-1009: baggage, $640.00 claimed",
      "To do CLM-1010: trip delay, $310.00 claimed",
    ],
    REFRESH,
  );

  await writeTodos(page, "run-e2e-1", [
    ["CLM-1009: baggage, $640.00 claimed", "done"],
    ["CLM-1010: trip delay, $310.00 claimed", "in_progress"],
  ]);
  const done = todoItems(page).first().getByText("Done", { exact: true });
  await expect(done).toBeVisible(REFRESH);
  await expect(done).toHaveCSS("background-color", SEA_GREEN);

  const summary =
    "Worked 2 claims: CLM-1009 approved and paid, CLM-1010 referred.";
  await post(page, "/api/runs/run-e2e-1/end", { summary });
  await expect(run.getByRole("heading", { name: "Summary" })).toBeVisible(
    REFRESH,
  );
  await expect(run).toContainText(summary);
  await expect(run.getByText("Running", { exact: true })).toHaveCount(0);
  await expect(run).toContainText("Ended ");
});

test("a claim released twice is left for a handler, on the queue and on its page", async ({
  page,
}) => {
  for (const [thread, reason] of [
    ["CLM-1009-e2e-1", "The run ended without a decision"],
    ["CLM-1009-e2e-2", "The run failed with ReadTimeout: timed out"],
  ]) {
    await post(page, "/api/claims/CLM-1009/start", {});
    await post(page, "/api/claims/CLM-1009/release", {
      thread_id: thread,
      reason,
    });
  }
  const claims = (await (await page.request.get("/api/claims")).json()) as {
    status: string;
  }[];
  const left = claims.filter((claim) => claim.status === "left_for_handler");

  await page.goto("/");
  const badge = rowOf(page, "CLM-1009").getByText("Left for a handler", {
    exact: true,
  });
  await expect(badge).toHaveCSS("background-color", RASPBERRY);
  await expect(
    page
      .getByRole("region", { name: "Claims in each state" })
      .locator(".count")
      .last(),
  ).toHaveText(`Left for a handler ${String(left.length)}`);

  await rowOf(page, "CLM-1009").getByRole("link").click();
  const failed = panel(page, "Failed runs");
  await expect(failed.getByRole("listitem")).toHaveText([
    /CLM-1009-e2e-1The run ended without a decision$/,
    /CLM-1009-e2e-2The run failed with ReadTimeout: timed out$/,
  ]);
  await expect(panel(page, "Decision")).toHaveCount(0);
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }
});

test("the queue with a run and a claim with sections read fit phone and tablet screens", async ({
  page,
}) => {
  await post(page, "/api/runs", { run_id: "run-e2e-2", cap: 4 });
  await writeTodos(page, "run-e2e-2", [
    ["CLM-1010: trip delay, $310.00 claimed", "done"],
    ["CLM-1009: baggage, $640.00 claimed", "left_for_handler"],
    ["CLM-1012: emergency medical, $4,875.00 claimed", "in_progress"],
    ["CLM-1013: trip cancellation, $1,980.00 claimed", "to_do"],
  ]);
  await post(page, "/api/claims/CLM-1010/start", {});
  for (const detail of [
    "Policy wording 3. Trip Delay",
    "Claims manual 10. Meals without receipts",
  ]) {
    await post(page, "/api/claims/CLM-1010/steps", {
      thread_id: "CLM-1010-e2e",
      kind: "read",
      detail,
    });
  }
  await post(page, "/api/claims/CLM-1010/decision", {
    decision: "refer",
    payout: 0,
    reason:
      "The meals have no receipts and the carrier's letter doesn't give the cause of the delay. A handler should ask the carrier.",
    policy_section: "Claims manual 10. Meals without receipts",
  });

  await page.goto("/");
  const run = panel(page, "Current run");
  await expect(run).toContainText("run-e2e-2");
  await expect(run.getByText("To do", { exact: true })).toHaveCSS(
    "background-color",
    CERULEAN,
  );
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }

  await page.goto("/#/claims/CLM-1010");
  await expect(panel(page, "Decision").getByRole("listitem")).toHaveText([
    "Policy wording 3. Trip Delay",
    "Claims manual 10. Meals without receipts",
  ]);
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }
});
