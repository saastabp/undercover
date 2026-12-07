import type { DecisionKind, PaymentState, Status, TodoStatus } from "./api";
import {
  DECISION_LABELS,
  PAYMENT_LABELS,
  STATUS_LABELS,
  TODO_LABELS,
} from "./format";

/** A claim's state, in the brand's color for that state. */
export function StatusBadge({ status }: Readonly<{ status: Status }>) {
  return (
    <span className={`badge badge-${status}`}>{STATUS_LABELS[status]}</span>
  );
}

/** A to-do item's status, in the color of the claim state it matches. */
export function TodoBadge({ status }: Readonly<{ status: TodoStatus }>) {
  return <span className={`badge badge-${status}`}>{TODO_LABELS[status]}</span>;
}

/** The agent's decision: approved, declined or referred. */
export function DecisionBadge({
  decision,
}: Readonly<{ decision: DecisionKind }>) {
  return (
    <span className={`badge badge-${decision}`}>
      {DECISION_LABELS[decision]}
    </span>
  );
}

/** Paid as plain text; To confirm as an alert badge, since it needs a handler. */
export function PaymentLabel({ payment }: Readonly<{ payment: PaymentState }>) {
  if (payment === "paid") {
    return <span>{PAYMENT_LABELS.paid}</span>;
  }
  return (
    <span className="badge badge-to_confirm">{PAYMENT_LABELS.to_confirm}</span>
  );
}
