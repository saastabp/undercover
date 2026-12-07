import type { FailedRun } from "./api";
import { dateTime, times } from "./format";
import { Panel } from "./Panel";

/** A claim the agent couldn't work: its failed runs, each with its time and reason. */
export function FailedRuns({
  failedRuns,
}: Readonly<{ failedRuns: FailedRun[] }>) {
  const failed = times(failedRuns.length);
  return (
    <Panel title="Failed runs">
      <p className="story">
        {`The agent couldn't work this claim: its runs failed ${failed} before a decision, so it's left for a handler to decide.`}
      </p>
      <ol className="failed-runs">
        {failedRuns.map((run) => (
          <li key={run.thread_id}>
            <p>
              <time dateTime={run.failed_at}>{dateTime(run.failed_at)}</time>{" "}
              <span className="mono muted">{run.thread_id}</span>
            </p>
            <p>{run.reason}</p>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
