import { expect, test, type Page } from "@playwright/test";
import {
  SCREENS,
  panel,
  requestsTo,
  send,
  sidewaysScrolling,
  statusBadge,
} from "./helpers";

/** Records a step on a claim in the agent's place. */
function step(page: Page, claimId: string, kind: string, detail: string) {
  return send(page, "POST", `/api/claims/${claimId}/steps`, {
    thread_id: `${claimId}-e2e`,
    kind,
    detail,
  });
}

test("a claim's page follows the agent's run as it happens, through the decision and the payment to its closing note, then stops refreshing", async ({
  page,
}) => {
  await page.clock.install();
  await page.goto("/#/claims/CLM-1002");
  const steps = panel(page, "Agent steps");
  const lastFact = panel(page, "Decision").getByRole("definition").last();
  await expect(statusBadge(page)).toHaveText("Waiting");
  await expect(steps).toContainText(
    "The agent hasn't worked on this claim yet.",
  );

  await send(page, "POST", "/api/claims/CLM-1002/start", {});
  await expect(statusBadge(page)).toHaveText("In progress");
  await step(page, "CLM-1002", "note", "Run CLM-1002-e2e started");
  await step(
    page,
    "CLM-1002",
    "tool_call",
    'get_claim {"claim_id": "CLM-1002"}',
  );
  await expect(steps.getByRole("listitem")).toHaveText([
    /^Note .+Run CLM-1002-e2e started$/,
    /^Tool call .+get_claim \{"claim_id": "CLM-1002"\}$/,
  ]);

  // Deciding isn't the end of the run: the agent goes on to pay the claim.
  await send(page, "POST", "/api/claims/CLM-1002/decision", {
    decision: "approve",
    payout: 580,
    reason:
      "The checked bag was lost by the carrier during the covered trip. The eligible items, less the carrier's payment and the deductible, come to $580.00.",
    policy_section: "5. Baggage and Personal Effects",
  });
  await expect(statusBadge(page)).toHaveText("Decided");
  await expect(lastFact).toHaveText("Not paid yet");
  await send(page, "POST", "/api/claims/CLM-1002/payments", { amount: 580 });
  await step(page, "CLM-1002", "reply", "Approved and paid $580.00.");
  await expect(lastFact).toHaveText("the UnderCover Agent");
  await expect(steps.getByRole("listitem")).toHaveCount(3);

  await step(page, "CLM-1002", "note", "Run CLM-1002-e2e ended");
  await expect(steps.getByRole("listitem").last()).toHaveText(
    /^Note .+Run CLM-1002-e2e ended$/,
  );

  const refreshes = requestsTo(page, "/api/claims/CLM-1002");
  await page.clock.runFor(10000);
  expect(refreshes).toEqual([]);
});

test("long steps fit phone and tablet screens", async ({ page }) => {
  const claim = await page.request.get("/api/claims/CLM-1005");
  const result = `get_claim: ${JSON.stringify(await claim.json()).slice(0, 500)} ...`;
  await send(page, "POST", "/api/claims/CLM-1005/start", {});
  await step(page, "CLM-1005", "tool_result", result);

  await page.goto("/#/claims/CLM-1005");
  await expect(panel(page, "Agent steps")).toContainText(result);
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }
});
