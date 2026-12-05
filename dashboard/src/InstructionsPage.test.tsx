import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InstructionsPage } from "./InstructionsPage";
import { serve } from "./testData";

const TEXT = [
  "# The UnderCover Agent",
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

it("shows the agent's instructions exactly as the backend serves them", async () => {
  serve({ "/api/instructions": { text: TEXT } });
  render(<InstructionsPage />);
  expect(screen.getByText("Loading the instructions…")).toBeDefined();

  const panel = await screen.findByRole("region", { name: "Instructions" });
  expect(panel.textContent).toBe(TEXT);
  expect(
    screen.getByRole("heading", { level: 1, name: "Agent instructions" }),
  ).toBeDefined();
});

it("has no way to edit the instructions", async () => {
  serve({ "/api/instructions": { text: TEXT } });
  const { container } = render(<InstructionsPage />);
  await screen.findByRole("region", { name: "Instructions" });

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
