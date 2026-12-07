import { expect, test, type Page } from "@playwright/test";
import { SCREENS, rowOf, sidewaysScrolling } from "./helpers";

interface Summary {
  claim_id: string;
  status: string;
}

/** The queue as the backend has it, oldest first. Other test files move claims on. */
async function queue(page: Page): Promise<Summary[]> {
  const response = await page.request.get("/api/claims");
  return (await response.json()) as Summary[];
}

/** The list of claims, below the counts and the run. */
function list(page: Page) {
  return page.getByRole("region", { name: "Claims", exact: true });
}

/** The links to the claims the list shows. */
function shown(page: Page) {
  return list(page).getByRole("link");
}

function pager(page: Page) {
  return page.getByRole("navigation", { name: "Pages" });
}

for (const [screen, width, height] of SCREENS) {
  test(`on a ${screen}, the paging bar stays on screen, and Next and Prev turn the pages`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const order = (await queue(page)).map((claim) => claim.claim_id);
    await page.goto("/#/?show=10");
    await expect(shown(page)).toHaveText(order.slice(0, 10));

    await list(page).evaluate((element) => {
      element.scrollIntoView({ block: "start" });
    });
    await expect(pager(page), "list at its top").toBeInViewport({ ratio: 1 });
    await rowOf(page, order[5]).evaluate((element) => {
      element.scrollIntoView({ block: "center" });
    });
    await expect(pager(page), "list at its middle").toBeInViewport({
      ratio: 1,
    });
    await page.evaluate(() => {
      window.scrollTo(0, document.documentElement.scrollHeight);
    });
    await expect(pager(page), "list at its end").toBeInViewport({ ratio: 1 });
    expect(await sidewaysScrolling(page)).toEqual([]);

    // From the end of the list, Next shows the next page from its top.
    await pager(page).getByRole("button", { name: "Next" }).click();
    await expect(shown(page)).toHaveText(order.slice(10, 20));
    await expect(shown(page).first()).toBeInViewport();
    expect(await sidewaysScrolling(page)).toEqual([]);

    await page.evaluate(() => {
      window.scrollTo(0, document.documentElement.scrollHeight);
    });
    await pager(page).getByRole("button", { name: "Prev" }).click();
    await expect(shown(page)).toHaveText(order.slice(0, 10));
    await expect(shown(page).first()).toBeInViewport();
  });
}

test("Next and Prev keep the keyboard's focus at the last page and the first", async ({
  page,
}) => {
  const total = (await queue(page)).length;
  const pages = Math.ceil(total / 10);
  // Each press waits for its page to be drawn, not only for the address to
  // change: a key pressed in between would reach the last page's buttons.
  const drawn = (at: number) =>
    expect(pager(page)).toContainText(
      `Showing ${String((at - 1) * 10 + 1)}–${String(Math.min(at * 10, total))} of ${String(total)}`,
    );
  await page.goto(`/#/?show=10&page=${String(pages - 1)}`);
  await drawn(pages - 1);
  const next = pager(page).getByRole("button", { name: "Next" });
  const prev = pager(page).getByRole("button", { name: "Prev" });

  await next.focus();
  await page.keyboard.press("Enter");
  await drawn(pages);
  await expect(next).toHaveAttribute("aria-disabled", "true");
  await expect(next).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`page=${String(pages)}$`));
  await drawn(pages);

  await page.keyboard.press("Shift+Tab");
  await expect(prev).toBeFocused();
  for (let at = pages - 1; at >= 1; at--) {
    await page.keyboard.press("Space");
    await drawn(at);
  }
  await expect(page).toHaveURL(/#\/\?show=10$/);
  await expect(prev).toHaveAttribute("aria-disabled", "true");
  await expect(prev).toBeFocused();
});

test("a filter and a page survive a reload, and opening a claim and going back", async ({
  page,
}) => {
  const waiting = (await queue(page))
    .filter((claim) => claim.status === "waiting")
    .map((claim) => claim.claim_id);
  const count = page.getByRole("button", { name: /^Waiting \d+$/ });
  await page.goto("/");
  await expect(shown(page).first()).toBeVisible();

  // Choosing a count keeps the page where it is.
  await page.evaluate(() => {
    window.scrollTo(0, 100);
  });
  await count.click();
  await expect(count).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => window.scrollY)).toBe(100);

  await pager(page).getByRole("combobox").selectOption("10");
  await expect(shown(page)).toHaveText(waiting.slice(0, 10));
  await pager(page).getByRole("button", { name: "Next" }).click();
  const view = /#\/\?state=waiting&show=10&page=2$/;
  await expect(page).toHaveURL(view);
  const second = waiting.slice(10, 20);
  await expect(shown(page)).toHaveText(second);

  await page.reload();
  await expect(shown(page)).toHaveText(second);
  await expect(count).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("link", { name: second[0], exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(second[0]);
  await page.getByRole("link", { name: "← Back to the queue" }).click();
  await expect(page).toHaveURL(view);
  await expect(shown(page)).toHaveText(second);

  const main = page.getByRole("navigation", { name: "Main" });
  await main.getByRole("link", { name: "Queue" }).click();
  await expect(page).toHaveURL(/#\/$/);
  await expect(count).toHaveAttribute("aria-pressed", "false");
});
