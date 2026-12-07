import { expect, type Locator, type Page } from "@playwright/test";

/** Phone and tablet screens, as name, width and height. */
export const SCREENS = [
  ["phone", 360, 800],
  ["tablet", 768, 1024],
  ["landscape tablet", 1024, 768],
] as const;

/** The brand's colors, from docs/BRAND.md, as the browser reports them. */
export const BRAND = {
  seaGreen: "rgb(6, 214, 160)",
  marigold: "rgb(255, 193, 69)",
  cerulean: "rgb(17, 138, 178)",
  raspberry: "rgb(239, 71, 111)",
  midnight: "rgb(7, 59, 76)",
  white: "rgb(255, 255, 255)",
} as const;

/** The queue's 5-second refresh, with time to spare. */
export const QUEUE_REFRESH = { timeout: 7000 };

/** The queue's row for a claim. */
export function rowOf(page: Page, claimId: string): Locator {
  return page
    .getByRole("row")
    .filter({ has: page.getByRole("link", { name: claimId, exact: true }) });
}

/** A panel on the claim page, by its heading. */
export function panel(page: Page, name: string): Locator {
  return page.getByRole("region", { name, exact: true });
}

/** The status badge beside the claim page's title. */
export function statusBadge(page: Page): Locator {
  return page.locator(".claim-head .badge");
}

/** Calls the backend in the agent's place, through the dashboard's proxy, and expects it to succeed. */
export async function send(
  page: Page,
  method: "POST" | "PUT",
  path: string,
  data: object,
) {
  const response = await page.request.fetch(path, { method, data });
  expect(response.status(), await response.text()).toBe(200);
}

/** What scrolls sideways: the page, or a panel by its heading or label. */
export function sidewaysScrolling(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    [document.documentElement, ...document.querySelectorAll(".panel")]
      .filter((element) => element.scrollWidth > element.clientWidth)
      .map((element) =>
        element === document.documentElement
          ? "page"
          : (element.querySelector("h2")?.textContent ??
            element.getAttribute("aria-label") ??
            element.className),
      ),
  );
}

/** The paths of the requests the page makes from now on that start with a prefix. */
export function requestsTo(page: Page, prefix: string): string[] {
  const paths: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith(prefix)) {
      paths.push(path);
    }
  });
  return paths;
}
