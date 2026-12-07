import { useEffect, useState } from "react";
import { getCurrentRun, listClaims, type ClaimSummary, type Run } from "./api";
import { DecisionBadge, PaymentLabel, StatusBadge } from "./badges";
import { STATUSES, date, label, money } from "./format";
import { RunPanel } from "./RunPanel";

const QUEUE_REFRESH_MS = 5000;

interface Loaded {
  claims: ClaimSummary[];
  run: Run | null;
}

/** The queue: a count for each state, the agent's current run, then every claim, oldest first. */
export function Queue() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const refresh = () => {
      Promise.all([listClaims(), getCurrentRun()])
        .then(([claims, run]) => {
          setLoaded({ claims, run });
          setFailed(false);
        })
        .catch(() => {
          setFailed(true);
        });
    };
    refresh();
    const timer = setInterval(refresh, QUEUE_REFRESH_MS);
    return () => {
      clearInterval(timer);
    };
  }, []);

  return (
    <>
      <h1>Claims queue</h1>
      {failed && (
        <p className="alert" role="alert">
          The backend isn't responding. The queue will update when it's back.
        </p>
      )}
      {loaded === null ? (
        <p className="muted">Loading the queue…</p>
      ) : (
        <>
          <Counts claims={loaded.claims} />
          <RunPanel run={loaded.run} />
          <ClaimsTable claims={loaded.claims} />
        </>
      )}
    </>
  );
}

function Counts({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
    <section className="counts" aria-label="Claims in each state">
      {STATUSES.map((status) => (
        <div key={status} className="panel count">
          <StatusBadge status={status} />{" "}
          <span className="count-number">
            {claims.filter((claim) => claim.status === status).length}
          </span>
        </div>
      ))}
    </section>
  );
}

function ClaimsTable({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
    <section className="panel" aria-label="Claims">
      <table className="queue">
        <thead>
          <tr>
            <th scope="col">Claim</th>
            <th scope="col">Submitted</th>
            <th scope="col">Customer</th>
            <th scope="col">Type</th>
            <th scope="col" className="amount">
              Claimed
            </th>
            <th scope="col">Status</th>
            <th scope="col">Decision</th>
            <th scope="col" className="amount">
              Payout
            </th>
            <th scope="col">Payment</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_id}>
              <td>
                <a
                  className="row-link mono"
                  href={`#/claims/${encodeURIComponent(claim.claim_id)}`}
                >
                  {claim.claim_id}
                </a>
              </td>
              <td>{date(claim.submitted_on)}</td>
              <td>{claim.customer_name}</td>
              <td>{label(claim.claim_type)}</td>
              <td className="amount mono">{money(claim.amount_claimed)}</td>
              <td>
                <StatusBadge status={claim.status} />
              </td>
              <td>
                {claim.decision && <DecisionBadge decision={claim.decision} />}
              </td>
              <td className="amount mono">
                {claim.payout === null ? "" : money(claim.payout)}
              </td>
              <td>
                {claim.payment && <PaymentLabel payment={claim.payment} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
