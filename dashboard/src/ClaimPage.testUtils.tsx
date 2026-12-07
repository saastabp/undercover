import { render, screen, within } from "@testing-library/react";
import type { Claim, Policy } from "./api";
import { ClaimPage } from "./ClaimPage";
import { POLICY, claimRoutes, serve } from "./testData";

/** A term and its value in a panel's list of facts. */
export type Fact = [string | null, string | null];

/** Renders a claim's page with the backend serving it, and waits for it. */
export async function renderClaim(claim: Claim, policy: Policy = POLICY) {
  serve(claimRoutes(claim, policy));
  render(<ClaimPage claimId={claim.claim_id} />);
  await screen.findByRole("heading", { level: 1, name: claim.claim_id });
}

/** A panel, found by its heading. */
export function panel(title: string): HTMLElement {
  return screen.getByRole("region", { name: title });
}

/** Each term and its value in a panel's list of facts, in order. */
export function factsIn(title: string): Fact[] {
  return within(panel(title))
    .getAllByRole("term")
    .map((term) => [
      term.textContent,
      term.nextElementSibling?.textContent ?? null,
    ]);
}

/** The headings of the page's panels, top to bottom. */
export function panelTitles(): (string | null)[] {
  return screen
    .getAllByRole("heading", { level: 2 })
    .map((heading) => heading.textContent);
}
