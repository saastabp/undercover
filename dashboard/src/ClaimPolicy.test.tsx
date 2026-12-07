import { cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { factsIn, renderClaim, type Fact } from "./ClaimPage.testUtils";
import { ADVENTURE_SPORTS, CLAIM, ELECTRONICS_PLUS, POLICY } from "./testData";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each<[string, Fact[]]>([
  [
    "trip_cancellation",
    [["Cancellation and interruption maximum", "$5,000.00"]],
  ],
  [
    "trip_interruption",
    [["Cancellation and interruption maximum", "$5,000.00"]],
  ],
  [
    "trip_delay",
    [
      ["Waiting period", "6 hours"],
      ["Trip delay maximum", "$800.00"],
    ],
  ],
  [
    "baggage_delay",
    [
      ["Waiting period", "12 hours"],
      ["Baggage delay maximum", "$300.00"],
    ],
  ],
  [
    "baggage",
    [
      ["Baggage maximum", "$1,500.00"],
      ["Per-item limit", "$300.00"],
      ["Deductible", "$50.00"],
    ],
  ],
  ["passport", [["Passport maximum", "$250.00"]]],
  [
    "emergency_medical",
    [
      ["Emergency medical maximum", "$100,000.00"],
      ["Deductible", "$50.00"],
    ],
  ],
])("shows the plan's limits for a %s claim", async (claimType, rows) => {
  await renderClaim({ ...CLAIM, claim_type: claimType });
  expect(factsIn("Policy").slice(7)).toEqual(rows);
});

it("shows Electronics Plus and its limit on a baggage claim", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["electronics_plus"],
    add_on_details: [ELECTRONICS_PLUS],
  };
  await renderClaim({ ...CLAIM, claim_type: "baggage" }, policy);
  const facts = factsIn("Policy");
  expect(facts[2]).toEqual(["Add-ons", "Electronics Plus"]);
  expect(facts.slice(7)).toEqual([
    ["Baggage maximum", "$1,500.00"],
    ["Per-item limit", "$300.00"],
    ["Electronics per-item limit", "$1,200.00"],
    ["Deductible", "$50.00"],
  ]);
});

it("finds the electronics limit after an add-on without one", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["adventure_sports", "electronics_plus"],
    add_on_details: [ADVENTURE_SPORTS, ELECTRONICS_PLUS],
  };
  await renderClaim({ ...CLAIM, claim_type: "baggage" }, policy);
  const facts = factsIn("Policy");
  expect(facts[2]).toEqual(["Add-ons", "Adventure Sports, Electronics Plus"]);
  expect(facts).toContainEqual(["Electronics per-item limit", "$1,200.00"]);
});

it("leaves out the electronics limit when no add-on raises it", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["adventure_sports"],
    add_on_details: [ADVENTURE_SPORTS],
  };
  await renderClaim({ ...CLAIM, claim_type: "baggage" }, policy);
  expect(factsIn("Policy").slice(7)).toEqual([
    ["Baggage maximum", "$1,500.00"],
    ["Per-item limit", "$300.00"],
    ["Deductible", "$50.00"],
  ]);
});

it("leaves out the electronics limit on other claims", async () => {
  const policy = {
    ...POLICY,
    add_ons: ["electronics_plus"],
    add_on_details: [ELECTRONICS_PLUS],
  };
  await renderClaim(CLAIM, policy);
  expect(factsIn("Policy").slice(7)).toEqual([
    ["Waiting period", "6 hours"],
    ["Trip delay maximum", "$800.00"],
  ]);
});
