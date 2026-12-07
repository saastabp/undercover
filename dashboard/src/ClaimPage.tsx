import { useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  getClaim,
  getClaimHistory,
  getPolicy,
  listSteps,
  type Claim,
  type ClaimHistory,
  type Policy,
  type Step,
} from "./api";
import { StatusBadge } from "./badges";
import { DecisionPanel } from "./DecisionPanel";
import { FailedRuns } from "./FailedRuns";
import { date, label } from "./format";
import { Amount, Facts, Panel, type Row } from "./Panel";
import { DEFAULT_VIEW, viewHash, type QueueView } from "./queueView";
import { Steps } from "./Steps";

const CLAIM_REFRESH_MS = 2000;

type OnDone = (claim: Claim) => void;

interface Loaded {
  claim: Claim;
  policy: Policy;
  history: ClaimHistory;
  steps: Step[];
}

async function load(claimId: string): Promise<Loaded> {
  const claim = await getClaim(claimId);
  const [policy, history, steps] = await Promise.all([
    getPolicy(claim.policy_id),
    getClaimHistory(claim.customer_id),
    listSteps(claimId),
  ]);
  return { claim, policy, history, steps };
}

/**
 * One claim in full, with the decision at the top once there is one. Its
 * back link returns to the view of the queue the claim was opened from.
 */
export function ClaimPage({
  claimId,
  queueView = DEFAULT_VIEW,
}: Readonly<{ claimId: string; queueView?: QueueView }>) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);

  useEffect(() => {
    load(claimId)
      .then(setLoaded)
      .catch((reason: unknown) => {
        const missing = reason instanceof ApiError && reason.status === 404;
        setError(
          missing
            ? `There's no claim ${claimId}.`
            : "The claim couldn't be loaded. Check that the backend is running.",
        );
      });
  }, [claimId]);

  // The agent may yet start a waiting claim, or be working one in progress.
  // After it decides, it may still pay the claim and reply, and a failed run
  // still records its release, so refresh the claim and its steps until the
  // latest step is the run's closing note. A claim with no steps has no run
  // to wait for.
  const status = loaded?.claim.status;
  const lastStep = loaded?.steps.at(-1);
  const live =
    status === "waiting" ||
    status === "in_progress" ||
    (lastStep !== undefined && !closesRun(lastStep));
  useEffect(() => {
    if (!live) {
      return;
    }
    const timer = setInterval(() => {
      Promise.all([getClaim(claimId), listSteps(claimId)])
        .then(([claim, steps]) => {
          setLoaded((previous) => previous && { ...previous, claim, steps });
          setStale(false);
        })
        .catch(() => {
          setStale(true);
        });
    }, CLAIM_REFRESH_MS);
    return () => {
      clearInterval(timer);
    };
  }, [claimId, live]);

  function update(claim: Claim) {
    setLoaded((previous) => previous && { ...previous, claim });
  }

  let body: ReactNode;
  if (error !== null) {
    body = (
      <p className="alert" role="alert">
        {error}
      </p>
    );
  } else if (loaded === null) {
    body = <p className="muted">Loading {claimId}…</p>;
  } else {
    body = <ClaimDetails {...loaded} onDone={update} />;
  }

  return (
    <>
      <a href={viewHash(queueView)}>← Back to the queue</a>
      {stale && (
        <p className="alert" role="alert">
          The backend isn't responding. The claim will update when it's back.
        </p>
      )}
      {body}
    </>
  );
}

/** Whether a step is its run's closing note, the last step the agent records in a run. */
function closesRun(step: Step): boolean {
  return step.kind === "note" && step.detail === `Run ${step.thread_id} ended`;
}

function ClaimDetails({
  claim,
  policy,
  history,
  steps,
  onDone,
}: Readonly<Loaded & { onDone: OnDone }>) {
  return (
    <>
      <div className="claim-head">
        <h1>
          <span className="mono">{claim.claim_id}</span>
        </h1>
        <StatusBadge status={claim.status} />
      </div>
      <p className="story">{claim.summary}</p>
      {claim.decision && (
        <DecisionPanel
          claim={claim}
          decision={claim.decision}
          steps={steps}
          onDone={onDone}
        />
      )}
      {claim.status === "left_for_handler" && (
        <FailedRuns failedRuns={claim.failed_runs} />
      )}
      <div className="columns">
        <Panel title="Claim">
          <Facts
            rows={[
              ["Customer", claim.customer_name],
              ["Type", label(claim.claim_type)],
              ["Submitted", date(claim.submitted_on)],
              [
                "Incident",
                `${date(claim.incident_date)}, ${claim.incident_location}`,
              ],
              ["Amount claimed", <Amount value={claim.amount_claimed} />],
            ]}
          />
        </Panel>
        <Panel title="Policy">
          <Facts rows={policyRows(policy, claim.claim_type)} />
        </Panel>
      </div>
      <Panel title="Story">
        <p className="story">{claim.story}</p>
      </Panel>
      <Panel title="Items">
        <Items claim={claim} />
      </Panel>
      <Panel title="Documents">
        {claim.documents.map((doc) => (
          <article key={doc.name} className="document">
            <p>
              <strong>{doc.name}</strong>{" "}
              <span className="muted">{label(doc.type)}</span>
            </p>
            <p>{doc.content}</p>
          </article>
        ))}
      </Panel>
      <Panel title="Previous claims">
        <History history={history} />
      </Panel>
      <Panel title="Agent steps">
        <Steps steps={steps} />
      </Panel>
    </>
  );
}

function policyRows(policy: Policy, claimType: string): Row[] {
  const { trip } = policy;
  const addOns = policy.add_on_details.map((addOn) => addOn.name).join(", ");
  return [
    ["Policy", <span className="mono">{policy.policy_id}</span>],
    ["Plan", policy.plan_limits.name],
    ["Add-ons", addOns || "None"],
    ["Bought", date(policy.purchased_on)],
    [
      "Trip",
      `${trip.destination}, ${date(trip.departs_on)} to ${date(trip.returns_on)}`,
    ],
    ["Trip cost", <Amount value={trip.trip_cost} />],
    ["Travelers", policy.travelers.join(", ")],
    ...limitRows(policy, claimType),
  ];
}

function limitRows(policy: Policy, claimType: string): Row[] {
  const plan = policy.plan_limits;
  const hours = (count: number) => `${String(count)} hours`;
  const cancellation: Row[] = [
    [
      "Cancellation and interruption maximum",
      <Amount value={plan.trip_cancellation_max} />,
    ],
  ];
  const byType: Partial<Record<string, Row[]>> = {
    trip_cancellation: cancellation,
    trip_interruption: cancellation,
    trip_delay: [
      ["Waiting period", hours(plan.trip_delay_waiting_hours)],
      ["Trip delay maximum", <Amount value={plan.trip_delay_max} />],
    ],
    baggage_delay: [
      ["Waiting period", hours(plan.baggage_delay_waiting_hours)],
      ["Baggage delay maximum", <Amount value={plan.baggage_delay_max} />],
    ],
    baggage: [
      ["Baggage maximum", <Amount value={plan.baggage_max} />],
      ["Per-item limit", <Amount value={plan.per_item_limit} />],
    ],
    passport: [["Passport maximum", <Amount value={plan.passport_max} />]],
    emergency_medical: [
      [
        "Emergency medical maximum",
        <Amount value={plan.emergency_medical_max} />,
      ],
    ],
  };
  const rows = [...(byType[claimType] ?? [])];
  const electronics = policy.add_on_details
    .map((addOn) => addOn.electronics_per_item_limit)
    .find((limit) => limit !== null);
  if (claimType === "baggage" && electronics !== undefined) {
    rows.push(["Electronics per-item limit", <Amount value={electronics} />]);
  }
  if (policy.deductible_applies_to.includes(claimType)) {
    rows.push(["Deductible", <Amount value={plan.deductible} />]);
  }
  return rows;
}

function Items({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <table>
      <thead>
        <tr>
          <th scope="col">Item</th>
          <th scope="col">Category</th>
          <th scope="col" className="amount">
            Amount
          </th>
        </tr>
      </thead>
      <tbody>
        {claim.items.map((item) => (
          <tr key={item.description}>
            <td>{item.description}</td>
            <td>{label(item.category)}</td>
            <td className="amount">
              <Amount value={item.amount} />
            </td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th scope="row" colSpan={2}>
            Total claimed
          </th>
          <td className="amount">
            <Amount value={claim.amount_claimed} />
          </td>
        </tr>
      </tfoot>
    </table>
  );
}

function History({ history }: Readonly<{ history: ClaimHistory }>) {
  if (history.previous_claims.length === 0) {
    return <p className="muted">No previous claims.</p>;
  }
  return (
    <table className="history">
      <thead>
        <tr>
          <th scope="col">Claim</th>
          <th scope="col">Filed</th>
          <th scope="col">Type</th>
          <th scope="col">Summary</th>
          <th scope="col">Outcome</th>
          <th scope="col" className="amount">
            Paid
          </th>
        </tr>
      </thead>
      <tbody>
        {history.previous_claims.map((previous) => (
          <tr key={previous.claim_id}>
            <td className="mono">{previous.claim_id}</td>
            <td>{date(previous.filed_on)}</td>
            <td>{label(previous.claim_type)}</td>
            <td>{previous.summary}</td>
            <td>{label(previous.outcome)}</td>
            <td className="amount">
              <Amount value={previous.amount_paid} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
