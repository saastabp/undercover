import { expect, test, type Locator } from "@playwright/test";
import { SCREENS, panel, post, rowOf, sidewaysScrolling } from "./helpers";

const SEA_GREEN = "rgb(6, 214, 160)";
const CERULEAN = "rgb(17, 138, 178)";
const MIDNIGHT = "rgb(7, 59, 76)";
const WHITE = "rgb(255, 255, 255)";

const REASON =
  "Meridian Air canceled the flight for a crew problem, which the trip delay section covers. The hotel, meals and taxis come to $420.00, within the $800.00 maximum.";

/** The font size, in pixels, of an element's text. */
function fontSize(locator: Locator): Promise<number> {
  return locator.evaluate((element) =>
    parseFloat(getComputedStyle(element).fontSize),
  );
}

test("the queue shows all 25 claims oldest first, with the backend's counts", async ({
  page,
}) => {
  await page.goto("/");
  const response = await page.request.get("/api/claims");
  const claims = (await response.json()) as {
    claim_id: string;
    status: string;
  }[];
  const order = claims.map((claim) => claim.claim_id);
  expect(order).toHaveLength(25);
  expect(order.slice(0, 3)).toEqual(["CLM-1001", "CLM-1008", "CLM-1011"]);
  expect(order.slice(-2)).toEqual(["CLM-1006", "CLM-1020"]);
  await expect(page.getByRole("table").getByRole("link")).toHaveText(order);

  // Other test files move claims on, so the counts come from the backend.
  const count = (status: string) =>
    String(claims.filter((claim) => claim.status === status).length);
  await expect(
    page
      .getByRole("region", { name: "Claims in each state" })
      .locator(".count"),
  ).toHaveText([
    `Waiting ${count("waiting")}`,
    `In progress ${count("in_progress")}`,
    `Waiting for sign-off ${count("waiting_for_signoff")}`,
    `Decided ${count("decided")}`,
    `Left for a handler ${count("left_for_handler")}`,
  ]);
  const waiting = rowOf(page, "CLM-1001").getByText("Waiting", { exact: true });
  await expect(waiting).toHaveCSS("background-color", CERULEAN);
  await expect(waiting).toHaveCSS("color", WHITE);
});

test("a claim opens from the queue in full, and the back link returns", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "CLM-1001", exact: true }).click();

  await expect(page).toHaveURL(/#\/claims\/CLM-1001$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("CLM-1001");
  await expect(panel(page, "Claim")).toContainText("Maya Patel");
  await expect(panel(page, "Policy")).toContainText("UnderCover Premium");
  await expect(panel(page, "Story")).toContainText("canceled by Meridian Air");
  await expect(panel(page, "Items").getByRole("row")).toHaveCount(5);
  await expect(panel(page, "Documents").getByRole("article")).toHaveCount(4);
  await expect(panel(page, "Previous claims")).toContainText("CLM-0412");
  await expect(panel(page, "Decision")).toHaveCount(0);
  const title = page.getByRole("heading", { level: 1 }).getByText("CLM-1001");
  expect(await fontSize(title)).toBeGreaterThan(
    await fontSize(panel(page, "Claim").getByRole("heading")),
  );

  await page.getByRole("link", { name: "← Back to the queue" }).click();
  await expect(page).toHaveURL(/#\/$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Claims queue",
  );
});

test("a decision made through the API shows in the queue and on the claim", async ({
  page,
}) => {
  await page.goto("/");
  const row = rowOf(page, "CLM-1001");
  await expect(row.getByText("Waiting", { exact: true })).toBeVisible();

  await post(page, "/api/claims/CLM-1001/start", {});
  await post(page, "/api/claims/CLM-1001/decision", {
    decision: "approve",
    payout: 420,
    reason: REASON,
    policy_section: "3. Trip Delay",
  });
  await post(page, "/api/claims/CLM-1001/payments", { amount: 420 });

  // No reload: the queue's 5-second refresh picks up the decision.
  await expect(row.getByRole("cell")).toHaveText(
    [
      "CLM-1001",
      "Jun 24, 2026",
      "Maya Patel",
      "Trip delay",
      "$420.00",
      "Decided",
      "Approved",
      "$420.00",
      "Paid",
    ],
    { timeout: 7000 },
  );
  const decided = row.getByText("Decided", { exact: true });
  await expect(decided).toHaveCSS("background-color", SEA_GREEN);
  await expect(decided).toHaveCSS("color", MIDNIGHT);

  await row.getByRole("link").click();
  await expect(panel(page, "Decision").getByRole("definition")).toHaveText([
    "Approved",
    "$420.00",
    REASON,
    "3. Trip Delay",
    "None",
    /2026/,
    /^\$420\.00, /,
    "the UnderCover Agent",
  ]);
});

for (const [screen, width, height] of SCREENS) {
  test(`on a ${screen}, the queue and a claim fit the screen`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/");
    const row = rowOf(page, "CLM-1001");
    await expect(row.getByRole("cell").nth(5)).toBeInViewport({ ratio: 1 });
    expect(await sidewaysScrolling(page)).toEqual([]);

    await row.getByRole("link").click();
    await expect(panel(page, "Previous claims")).toContainText("CLM-0412");
    expect(await sidewaysScrolling(page)).toEqual([]);
  });
}
