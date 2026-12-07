import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { CLAIM, claimRoutes, serve, summaryOf } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

/** Renders the app at the given hash, with the backend serving CLM-1001. */
function renderAt(hash: string) {
  window.location.hash = hash;
  const fetchMock = serve({
    "/api/claims": [summaryOf(CLAIM)],
    "/api/runs/current": null,
    "/api/instructions": {
      queue: "# Running the queue",
      claim: "# Working a claim",
    },
    ...claimRoutes(CLAIM),
  });
  render(<App />);
  return fetchMock;
}

/** The header's link to a page, and whether it's marked as the page you're on. */
function navLink(name: string): [string | null, string | null] {
  const link = within(
    screen.getByRole("navigation", { name: "Main" }),
  ).getByRole("link", { name });
  return [link.getAttribute("href"), link.getAttribute("aria-current")];
}

it.each(["", "#/", "#/nowhere"])("shows the queue at %j", async (hash) => {
  renderAt(hash);
  expect(
    screen.getByRole("heading", { level: 1, name: "Claims queue" }),
  ).toBeDefined();
  expect(await screen.findByRole("link", { name: "CLM-1001" })).toBeDefined();
  expect(
    screen.getByRole("link", { name: "UnderCover" }).getAttribute("href"),
  ).toBe("#/");
});

it("shows a claim at #/claims/CLM-1001 without loading the queue", async () => {
  const fetchMock = renderAt("#/claims/CLM-1001");
  expect(
    await screen.findByRole("heading", { level: 1, name: "CLM-1001" }),
  ).toBeDefined();
  expect(fetchMock).not.toHaveBeenCalledWith("/api/claims");
});

it("decodes the claim ID in the hash", async () => {
  renderAt("#/claims/CLM%2D1001");
  expect(
    await screen.findByRole("heading", { level: 1, name: "CLM-1001" }),
  ).toBeDefined();
});

it("opens a claim from the queue and goes back", async () => {
  renderAt("#/");
  fireEvent.click(await screen.findByRole("link", { name: "CLM-1001" }));
  expect(
    await screen.findByRole("heading", { level: 1, name: "CLM-1001" }),
  ).toBeDefined();

  fireEvent.click(screen.getByRole("link", { name: "← Back to the queue" }));
  expect(
    await screen.findByRole("heading", { level: 1, name: "Claims queue" }),
  ).toBeDefined();
  expect(await screen.findByRole("link", { name: "CLM-1001" })).toBeDefined();
});

it("returns from a claim to the view of the queue it was opened from, while the header's Queue opens the default view", async () => {
  renderAt("#/?state=waiting&show=10");
  fireEvent.click(await screen.findByRole("link", { name: "CLM-1001" }));
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });
  const back = screen.getByRole("link", { name: "← Back to the queue" });
  expect(back.getAttribute("href")).toBe("#/?state=waiting&show=10");
  expect(navLink("Queue")[0]).toBe("#/");

  fireEvent.click(back);
  expect(await screen.findByText("Waiting: 1 claim")).toBeDefined();
  expect(
    screen
      .getByRole("button", { name: "Waiting 1" })
      .getAttribute("aria-pressed"),
  ).toBe("true");
});

it("returns to the default view from a claim opened by its address", async () => {
  renderAt("#/claims/CLM-1001");
  const back = await screen.findByRole("link", { name: "← Back to the queue" });
  expect(back.getAttribute("href")).toBe("#/");
});

it("shows the agent's instructions at #/instructions without loading the queue", async () => {
  const fetchMock = renderAt("#/instructions");
  expect(
    await screen.findByRole("region", { name: "Running the queue" }),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { level: 1, name: "Agent instructions" }),
  ).toBeDefined();
  expect(fetchMock).not.toHaveBeenCalledWith("/api/claims");
});

it("links the header to the queue and the instructions, marking the page you're on", async () => {
  renderAt("#/");
  expect(navLink("Queue")).toEqual(["#/", "page"]);
  expect(navLink("Instructions")).toEqual(["#/instructions", null]);

  fireEvent.click(screen.getByRole("link", { name: "Instructions" }));
  await screen.findByRole("heading", { level: 1, name: "Agent instructions" });
  expect(navLink("Queue")).toEqual(["#/", null]);
  expect(navLink("Instructions")).toEqual(["#/instructions", "page"]);

  window.location.hash = "#/claims/CLM-1001";
  await screen.findByRole("heading", { level: 1, name: "CLM-1001" });
  expect(navLink("Queue")[1]).toBeNull();
  expect(navLink("Instructions")[1]).toBeNull();
});
