import { expect, type Locator, type Page } from "@playwright/test";

/** Phone and tablet screens, as name, width and height. */
export const SCREENS = [
  ["phone", 360, 800],
  ["tablet", 768, 1024],
  ["landscape tablet", 1024, 768],
] as const;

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

/** Calls the backend in the agent's place, through the dashboard's proxy. */
export async function post(page: Page, path: string, data: object) {
  const response = await page.request.post(path, { data });
  expect(response.status(), await response.text()).toBe(200);
}

/** Replaces a resource through the dashboard's proxy, in the agent's place. */
export async function put(page: Page, path: string, data: object) {
  const response = await page.request.put(path, { data });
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
