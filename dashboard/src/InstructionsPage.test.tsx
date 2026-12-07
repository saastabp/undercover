import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InstructionsPage } from "./InstructionsPage";
import { serve } from "./testData";

const QUEUE = [
  "# Running the queue",
  "",
  "1. Call `list_waiting_claims`.",
  "2. Hand each claim to `work_claim`.",
].join("\n");
const CLAIM = [
  "# Working a claim",
  "",
  "You are the UnderCover Agent.",
  "",
  "1. Read the claim with `get_claim`.",
  "2. Decide, then call `record_decision` once.",
].join("\n");

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The text of the instructions under a heading, as the page shows it. */
function shown(title: string): string | null {
  const panel = screen.getByRole("region", { name: title });
  return panel.querySelector("pre")?.textContent ?? null;
}

it("shows both sets of instructions exactly as the backend serves them", async () => {
  serve({ "/api/instructions": { queue: QUEUE, claim: CLAIM } });
  render(<InstructionsPage />);
  expect(screen.getByText("Loading the instructions…")).toBeDefined();

  await screen.findByRole("region", { name: "Running the queue" });
  expect(shown("Running the queue")).toBe(QUEUE);
  expect(shown("Working a claim")).toBe(CLAIM);
  expect(
    screen.getByRole("heading", { level: 1, name: "Agent instructions" }),
  ).toBeDefined();
  expect(
    screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
  ).toEqual(["Running the queue", "Working a claim"]);
});

it("has no way to edit the instructions", async () => {
  serve({ "/api/instructions": { queue: QUEUE, claim: CLAIM } });
  const { container } = render(<InstructionsPage />);
  await screen.findByRole("region", { name: "Working a claim" });

  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
  expect(container.querySelector("[contenteditable]")).toBeNull();
});

it("says so when the instructions can't be loaded", async () => {
  serve({});
  render(<InstructionsPage />);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The instructions couldn't be loaded. Check that the backend is running.",
  );
});
