"""Work the claims queue from the command line.

``uv run -m agent`` runs the queue agent on every waiting claim, and
``uv run -m agent --cap 5`` on at most five. ``uv run -m agent CLM-1001`` works one
named claim with the claim agent alone. Each claim's outcome is printed on one line
as it comes back, then the run's summary; the logs go to stderr.
"""

import argparse
import logging
import sys
import uuid

from agent.main import Api, ClaimUnavailableError, report, run, segment
from agent.queue import run_queue

logger = logging.getLogger("undercover.agent")


def waiting_claims() -> list[str]:
    """List the waiting claims, oldest first, in the order of the backend's queue.

    Returns
    -------
    list[str]
        The claim IDs.
    """
    queue = Api(f"queue-{uuid.uuid4().hex[:8]}").call("GET", "/api/claims").json()
    return [claim["claim_id"] for claim in queue if claim["status"] == "waiting"]


def work_queue(cap: int | None) -> int:
    """Run the queue agent, printing each claim's report, then the summary.

    Parameters
    ----------
    cap : int or None
        The most claims the run may start, or None for every waiting claim.

    Returns
    -------
    int
        The exit status: 0 if no claims are waiting, or if every claim the run
        started was decided and none was missed; 1 otherwise.
    """
    waiting = waiting_claims()
    if not waiting:
        print("No claims are waiting.")
        return 0
    if cap is None:
        cap = len(waiting)
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    print(f"Run {run_id}: up to {cap} claims")
    try:
        outcome = run_queue(run_id, cap, on_report=print)
    except Exception as error:
        logger.exception("queue.run.failed run_id=%s", run_id)
        print(f"The run failed with {type(error).__name__}: {error}")
        return 1
    print()
    print(outcome.summary)
    if outcome.missed:
        print(f"Missed, still waiting within the cap: {', '.join(outcome.missed)}")
    if outcome.undecided or outcome.missed:
        return 1
    return 0


def work_claims(claim_ids: list[str]) -> int:
    """Work the named claims one at a time, each with the claim agent alone.

    Parameters
    ----------
    claim_ids : list[str]
        The claims to work.

    Returns
    -------
    int
        The exit status: 0 if every claim was decided, 1 if any wasn't.
    """
    status = 0
    for claim_id in claim_ids:
        thread_id = f"{claim_id}-{uuid.uuid4().hex[:8]}"
        try:
            claim = run(claim_id, thread_id)
        except ClaimUnavailableError as error:
            print(f"{claim_id}  not worked: {error}")
            status = 1
            continue
        except Exception:
            # One claim's failure shouldn't stop the next. The runner has
            # recorded the failed run on the claim.
            logger.exception(
                "agent.run.failed claim_id=%s thread_id=%s", claim_id, thread_id
            )
            path = f"/api/claims/{segment(claim_id)}"
            claim = Api(thread_id).call("GET", path).json()
        if claim["decision"] is None:
            status = 1
        print(report(claim))
    return status


def main(argv: list[str]) -> int:
    """Run the queue agent, or work the named claims.

    Parameters
    ----------
    argv : list[str]
        The command line's arguments: ``--cap N``, claim IDs, or neither.

    Returns
    -------
    int
        The exit status.
    """
    parser = argparse.ArgumentParser(
        prog="uv run -m agent",
        description="Run the queue agent on the waiting claims, or work named claims.",
    )
    parser.add_argument(
        "claim_ids", nargs="*", metavar="CLAIM_ID", help="work only these claims"
    )
    parser.add_argument(
        "--cap", type=int, help="the most claims the run may start (default: all)"
    )
    args = parser.parse_args(argv)
    if args.cap is not None and args.cap < 1:
        parser.error("--cap must be 1 or more")
    if args.cap is not None and args.claim_ids:
        parser.error("--cap is for a run of the queue, not for named claims")
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("undercover").setLevel(logging.INFO)
    if args.claim_ids:
        return work_claims(args.claim_ids)
    return work_queue(args.cap)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
