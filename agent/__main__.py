"""Work the claims queue from the command line.

``uv run -m agent`` runs the queue agent on every waiting claim, and
``uv run -m agent --cap 5`` on at most five. ``uv run -m agent CLM-1001`` works one
named claim with the claim agent alone. Each claim's outcome is printed on one line
as it comes back, then the run's summary; the logs go to stderr.

``main()`` loads ``.env`` and sets up the logs. Importing the agent's modules does
neither.
"""

import argparse
import logging
import sys

from dotenv import load_dotenv

from agent.api import Api, new_id, waiting_claims
from agent.main import work_one
from agent.queue import run_queue
from agent.report import claim_count, failure

logger = logging.getLogger("undercover.agent.cli")

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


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
    waiting = waiting_claims(Api(new_id("queue")))
    if not waiting:
        print("No claims are waiting.")
        return 0
    if cap is None:
        cap = len(waiting)
    run_id = new_id("run")
    print(f"Run {run_id}: up to {claim_count(cap)}")
    try:
        outcome = run_queue(run_id, cap, on_report=print)
    except Exception as error:
        logger.exception("queue.run.failed run_id=%s", run_id)
        print(failure(error))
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
        outcome = work_one(claim_id)
        if not outcome.decided:
            status = 1
        print(outcome.report)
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
    load_dotenv(override=True)
    logging.basicConfig(level=logging.WARNING, format=LOG_FORMAT)
    logging.getLogger("undercover").setLevel(logging.INFO)
    if args.claim_ids:
        return work_claims(args.claim_ids)
    return work_queue(args.cap)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
