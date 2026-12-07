import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  getCurrentRun,
  listClaims,
  type ClaimSummary,
  type Run,
  type Status,
} from "./api";
import { DecisionBadge, PaymentLabel, StatusBadge } from "./badges";
import { STATUSES, STATUS_LABELS, date, label, money } from "./format";
import {
  PAGE_SIZES,
  pageOf,
  pageSize,
  viewHash,
  type QueuePage,
  type QueueView,
} from "./queueView";
import { RunPanel } from "./RunPanel";

const QUEUE_REFRESH_MS = 5000;

interface Loaded {
  claims: ClaimSummary[];
  run: Run | null;
}

/** Shows another view of the queue, by putting it in the address. */
function showView(view: QueueView) {
  window.location.hash = viewHash(view);
}

/**
 * The queue: a count for each state, which filters the list, the agent's
 * current run, then the claims, oldest first, a page at a time.
 */
export function Queue({ view }: Readonly<{ view: QueueView }>) {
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
          <Counts claims={loaded.claims} view={view} />
          <RunPanel run={loaded.run} />
          <ClaimsList claims={loaded.claims} view={view} />
        </>
      )}
    </>
  );
}

/** A count of the claims in each state. Choosing one shows only its claims; choosing it again shows every claim. */
function Counts({
  claims,
  view,
}: Readonly<{ claims: ClaimSummary[]; view: QueueView }>) {
  return (
    <section className="counts" aria-label="Claims in each state">
      {STATUSES.map((status) => {
        const chosen = view.state === status;
        return (
          <button
            key={status}
            type="button"
            className="panel count"
            aria-pressed={chosen}
            onClick={() => {
              showView({ ...view, state: chosen ? null : status, page: 1 });
            }}
          >
            <StatusBadge status={status} />{" "}
            <span className="count-number">
              {claims.filter((claim) => claim.status === status).length}
            </span>
          </button>
        );
      })}
    </section>
  );
}

/** The claims the view shows, with the filter that's on and the paging bar. */
function ClaimsList({
  claims,
  view,
}: Readonly<{ claims: ClaimSummary[]; view: QueueView }>) {
  const list = useRef<HTMLElement>(null);
  const shown = pageOf(claims, view);

  // A new page brings the top of the list into view, if it's scrolled off.
  function turnTo(page: number) {
    const element = list.current;
    if (element !== null && element.getBoundingClientRect().top < 0) {
      element.scrollIntoView();
    }
    showView({ ...view, page });
  }

  let body: ReactNode = null;
  if (shown.total > 0) {
    body = <ClaimsTable claims={shown.claims} />;
  } else if (view.state === null) {
    body = <p className="muted">There are no claims in the queue.</p>;
  }

  return (
    <section ref={list} className="claims" aria-label="Claims">
      <div className="panel">
        {view.state !== null && (
          <FilterLine view={view} state={view.state} total={shown.total} />
        )}
        {body}
      </div>
      {shown.total > 0 && <Pager shown={shown} view={view} onTurn={turnTo} />}
    </section>
  );
}

/** Which state the list is filtered to and how many claims are in it, with a way back to every claim. */
function FilterLine({
  view,
  state,
  total,
}: Readonly<{ view: QueueView; state: Status; total: number }>) {
  const claims = total === 1 ? "claim" : "claims";
  const words =
    total === 0
      ? `No claims are ${STATUS_LABELS[state].toLowerCase()}.`
      : `${STATUS_LABELS[state]}: ${String(total)} ${claims}`;
  return (
    <p className="filter-line">
      <span>{words}</span>
      <button
        type="button"
        onClick={() => {
          showView({ ...view, state: null, page: 1 });
        }}
      >
        Show all claims
      </button>
    </p>
  );
}

/** The paging bar: how many claims to a page, which are shown, and Prev and Next. */
function Pager({
  shown,
  view,
  onTurn,
}: Readonly<{
  shown: QueuePage;
  view: QueueView;
  onTurn: (page: number) => void;
}>) {
  return (
    <nav className="pager" aria-label="Pages">
      <div className="panel pager-bar">
        <label>
          Show{" "}
          <select
            value={view.show}
            onChange={(event) => {
              showView({
                ...view,
                show: pageSize(event.target.value),
                page: 1,
              });
            }}
          >
            {PAGE_SIZES.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>{" "}
          per page
        </label>
        <p className="pager-place" aria-live="polite">
          {`Showing ${String(shown.first)}–${String(shown.last)} of ${String(shown.total)}`}
        </p>
        <span className="pager-turns">
          <Turn
            label="Prev"
            to={shown.page - 1}
            open={shown.page > 1}
            onTurn={onTurn}
          />
          <Turn
            label="Next"
            to={shown.page + 1}
            open={shown.page < shown.pages}
            onTurn={onTurn}
          />
        </span>
      </div>
    </nav>
  );
}

/**
 * Prev or Next. Where there's no page that way it's marked aria-disabled, not
 * disabled, and a press does nothing: a disabled button would drop the
 * keyboard's focus as Next reached the last page, or Prev the first.
 */
function Turn({
  label,
  to,
  open,
  onTurn,
}: Readonly<{
  label: "Prev" | "Next";
  to: number;
  open: boolean;
  onTurn: (page: number) => void;
}>) {
  return (
    <button
      type="button"
      aria-disabled={!open}
      onClick={() => {
        if (open) {
          onTurn(to);
        }
      }}
    >
      {label}
    </button>
  );
}

function ClaimsTable({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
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
            <td>{claim.payment && <PaymentLabel payment={claim.payment} />}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
