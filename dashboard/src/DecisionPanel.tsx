import type { Claim, Decision, Step } from "./api";
import { DecisionBadge, PaymentLabel } from "./badges";
import { dateTime } from "./format";
import { HandlerActions } from "./HandlerActions";
import { Amount, Facts, Panel, type Row } from "./Panel";

/** A claim's decision, the sections read for it, its sign-off and payment, and the handler's actions. */
export function DecisionPanel({
  claim,
  decision,
  steps,
  onDone,
}: Readonly<{
  claim: Claim;
  decision: Decision;
  steps: Step[];
  onDone: (claim: Claim) => void;
}>) {
  return (
    <Panel title="Decision">
      <Facts
        rows={[
          ["Decision", <DecisionBadge decision={decision.decision} />],
          ["Payout", <Amount value={decision.payout} />],
          ["Reason", decision.reason],
          ["Policy section", decision.policy_section],
          ["Sections read", <SectionsRead steps={steps} />],
          ["Decided", dateTime(decision.decided_at)],
          ...signOffAndPayment(claim),
        ]}
      />
      <HandlerActions claim={claim} onDone={onDone} />
    </Panel>
  );
}

/**
 * The sections of the wording and the manual the agent read in the run that
 * decided the claim, each once. That's the latest run: a decided claim can't
 * be started again.
 */
function SectionsRead({ steps }: Readonly<{ steps: Step[] }>) {
  const thread = steps.at(-1)?.thread_id;
  const read = steps
    .filter((step) => step.kind === "read" && step.thread_id === thread)
    .map((step) => step.detail);
  const sections = [...new Set(read)];
  if (sections.length === 0) {
    return <>None</>;
  }
  return (
    <ul className="sections">
      {sections.map((section) => (
        <li key={section}>{section}</li>
      ))}
    </ul>
  );
}

/** The rows for the claim's sign-off and payment, or for what it's waiting for. */
function signOffAndPayment(claim: Claim): Row[] {
  const rows: Row[] = [];
  if (claim.sign_off) {
    rows.push([
      "Signed off by",
      `${claim.sign_off.handler_name}, ${dateTime(claim.sign_off.signed_off_at)}`,
    ]);
  } else if (claim.status === "waiting_for_signoff") {
    rows.push(["Sign-off", "Waiting for a handler to sign off the payout"]);
  }
  if (claim.payment) {
    rows.push([
      "Paid",
      <>
        <Amount value={claim.payment.amount} />,{" "}
        {dateTime(claim.payment.paid_at)}
      </>,
    ]);
    rows.push([
      "Authorized by",
      claim.payment.authorized_by === "agent"
        ? "the UnderCover Agent"
        : claim.payment.authorized_by_name,
    ]);
  } else if (claim.payment_state === "to_confirm") {
    rows.push(["Payment", <PaymentLabel payment="to_confirm" />]);
  } else if (
    claim.decision?.decision === "approve" &&
    claim.status === "decided"
  ) {
    rows.push(["Payment", "Not paid yet"]);
  }
  return rows;
}
