import { useId } from "react";
import type { Run } from "./api";
import { TodoBadge } from "./badges";
import { dateTime } from "./format";

/** The queue agent's current run: its to-do list as it goes, then its summary. */
export function RunPanel({ run }: Readonly<{ run: Run | null }>) {
  const id = useId();
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>Current run</h2>
      {run === null ? (
        <p className="muted">The agent hasn't run the queue yet.</p>
      ) : (
        <RunDetails run={run} />
      )}
    </section>
  );
}

function RunDetails({ run }: Readonly<{ run: Run }>) {
  const running = run.ended_at === null;
  return (
    <>
      <p className="run-facts">
        <span className="mono">{run.run_id}</span>
        <span>Started {dateTime(run.started_at)}</span>
        <span>
          Up to {run.cap} {run.cap === 1 ? "claim" : "claims"}
        </span>
        {run.ended_at === null ? (
          <span className="badge badge-running">Running</span>
        ) : (
          <span>Ended {dateTime(run.ended_at)}</span>
        )}
      </p>
      {run.todos.length === 0 ? (
        <p className="muted">
          {running
            ? "The agent is planning the run."
            : "The run ended without a to-do list."}
        </p>
      ) : (
        <ol className="todos" aria-label="To-do list">
          {run.todos.map((todo) => (
            <li key={todo.position}>
              <TodoBadge status={todo.status} /> <span>{todo.content}</span>
            </li>
          ))}
        </ol>
      )}
      {run.summary !== null && (
        <>
          <h3>Summary</h3>
          <p className="story">{run.summary}</p>
        </>
      )}
    </>
  );
}
