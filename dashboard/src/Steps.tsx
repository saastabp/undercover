import type { Step } from "./api";
import { dateTime, label, time } from "./format";

/** The agent's steps on a claim, numbered, oldest first. */
export function Steps({ steps }: Readonly<{ steps: Step[] }>) {
  if (steps.length === 0) {
    return <p className="muted">The agent hasn't worked on this claim yet.</p>;
  }
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.step_id}>
          <p className="step-head">
            <strong className="step-kind">{label(step.kind)}</strong>{" "}
            <time
              className="muted"
              dateTime={step.created_at}
              title={dateTime(step.created_at)}
            >
              {time(step.created_at)}
            </time>
          </p>
          <p className="step-detail">{step.detail}</p>
        </li>
      ))}
    </ol>
  );
}
