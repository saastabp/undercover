import { expect, test, type Page } from "@playwright/test";
import type { Claim } from "../dashboard/src/api";
import {
  SCREENS,
  panel,
  rowOf,
  send,
  sidewaysScrolling,
  statusBadge,
} from "./helpers";

const REASON =
  "The hospital bills are for treatment the emergency medical section covers. The total after the deductible is within the plan maximum.";

/** Approves $1,250.00 in the agent's place: over the limit, so it waits for sign-off. */
async function approveOverTheLimit(page: Page, claimId: string) {
  await send(page, "POST", `/api/claims/${claimId}/start`, {});
  await send(page, "POST", `/api/claims/${claimId}/decision`, {
    decision: "approve",
    payout: 1250,
    reason: REASON,
    policy_section: "6. Emergency Medical",
  });
}

/** The claim as the backend has it now. */
async function claimFromBackend(page: Page, claimId: string): Promise<Claim> {
  const response = await page.request.get(`/api/claims/${claimId}`);
  return (await response.json()) as Claim;
}

test("a handler signs off a large approval, then another confirms its payment", async ({
  page,
}) => {
  await approveOverTheLimit(page, "CLM-1003");
  await page.goto("/#/claims/CLM-1003");
  const decision = panel(page, "Decision");
  const queue = page.getByRole("link", { name: "Queue", exact: true });
  await expect(statusBadge(page)).toHaveText("Waiting for sign-off");
  await expect(decision.getByRole("button")).toHaveText(["Sign off"]);

  await decision
    .getByLabel("Handler")
    .selectOption({ label: "Dana Whitfield" });
  await decision.getByRole("button", { name: "Sign off" }).click();
  await expect(decision.getByRole("button")).toHaveText([
    "Confirm payment of $1,250.00",
  ]);
  await expect(statusBadge(page)).toHaveText("Decided");
  await expect(decision.getByRole("definition").nth(6)).toHaveText(
    /^Dana Whitfield, /,
  );
  await expect(decision.getByRole("definition").nth(7)).toHaveText(
    "To confirm",
  );
  expect((await claimFromBackend(page, "CLM-1003")).payment).toBeNull();

  await queue.click();
  const cells = rowOf(page, "CLM-1003").getByRole("cell");
  await expect(cells.nth(5)).toHaveText("Decided");
  await expect(cells.nth(8)).toHaveText("To confirm");

  await rowOf(page, "CLM-1003").getByRole("link").click();
  await decision
    .getByLabel("Handler")
    .selectOption({ label: "Marcus Oyelaran" });
  await decision
    .getByRole("button", { name: "Confirm payment of $1,250.00" })
    .click();
  await expect(decision.getByRole("term")).toHaveText([
    "Decision",
    "Payout",
    "Reason",
    "Policy section",
    "Sections read",
    "Decided",
    "Signed off by",
    "Paid",
    "Authorized by",
  ]);
  await expect(decision.getByRole("definition")).toHaveText([
    "Approved",
    "$1,250.00",
    REASON,
    "6. Emergency Medical",
    "None",
    /\d/,
    /^Dana Whitfield, /,
    /^\$1,250\.00, /,
    "Marcus Oyelaran",
  ]);
  await expect(decision.getByRole("button")).toHaveCount(0);
  const claim = await claimFromBackend(page, "CLM-1003");
  expect(claim.sign_off?.handler_id).toBe("HND-01");
  expect(claim.payment).toMatchObject({
    amount: 1250,
    authorized_by: "HND-02",
    authorized_by_name: "Marcus Oyelaran",
  });

  await queue.click();
  await expect(cells.nth(8)).toHaveText("Paid");
});

test("the sign-off and payment forms fit phone and tablet screens", async ({
  page,
}) => {
  await approveOverTheLimit(page, "CLM-1011");
  await page.goto("/#/claims/CLM-1011");
  await expect(page.getByRole("button", { name: "Sign off" })).toBeVisible();
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }

  await send(page, "POST", "/api/claims/CLM-1011/sign-off", {
    handler_id: "HND-01",
  });
  await page.reload();
  await expect(
    page.getByRole("button", { name: "Confirm payment of $1,250.00" }),
  ).toBeVisible();
  for (const [screen, width, height] of SCREENS) {
    await page.setViewportSize({ width, height });
    expect(await sidewaysScrolling(page), screen).toEqual([]);
  }
});
