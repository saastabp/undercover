import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { SCREENS, sidewaysScrolling } from "./helpers";

/** Each panel's title and the file in backend/instructions/ it shows. */
const DOCUMENTS = [
  ["Running the queue", "queue.md"],
  ["Working a claim", "claim.md"],
] as const;

function instructions(file: string): string {
  return readFileSync(
    new URL(`../backend/instructions/${file}`, import.meta.url),
    "utf8",
  );
}

test("the instructions page shows backend/instructions/ as written, with no way to edit it", async ({
  page,
}) => {
  await page.goto("/");
  const link = page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Instructions" });
  await link.click();
  await expect(page).toHaveURL(/#\/instructions$/);
  await expect(link).toHaveAttribute("aria-current", "page");

  for (const [title, file] of DOCUMENTS) {
    await expect(
      page.getByRole("region", { name: title }).locator("pre"),
    ).toHaveJSProperty("textContent", instructions(file));
  }
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
  await expect(page.locator("[contenteditable]")).toHaveCount(0);
});

for (const [screen, width, height] of SCREENS) {
  test(`on a ${screen}, the instructions fit the screen`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/#/instructions");
    for (const [title] of DOCUMENTS) {
      await expect(page.getByRole("region", { name: title })).toBeVisible();
    }
    expect(await sidewaysScrolling(page)).toEqual([]);
  });
}
