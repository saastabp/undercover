import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { SCREENS, sidewaysScrolling } from "./helpers";

const INSTRUCTIONS = readFileSync(
  new URL("../backend/instructions/claim.md", import.meta.url),
  "utf8",
);

test("the instructions page shows backend/instructions/claim.md as written, with no way to edit it", async ({
  page,
}) => {
  await page.goto("/");
  const link = page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Instructions" });
  await link.click();
  await expect(page).toHaveURL(/#\/instructions$/);
  await expect(link).toHaveAttribute("aria-current", "page");

  await expect(
    page.getByRole("region", { name: "Instructions" }),
  ).toHaveJSProperty("textContent", INSTRUCTIONS);
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
  await expect(page.locator("[contenteditable]")).toHaveCount(0);
});

for (const [screen, width, height] of SCREENS) {
  test(`on a ${screen}, the instructions fit the screen`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/#/instructions");
    await expect(
      page.getByRole("region", { name: "Instructions" }),
    ).toBeVisible();
    expect(await sidewaysScrolling(page)).toEqual([]);
  });
}
