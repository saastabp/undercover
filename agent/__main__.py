"""Work the claims queue from the command line.

``uv run -m agent`` works every waiting claim, oldest first, and
``uv run -m agent CLM-1001`` works one claim. Each claim's outcome is printed on one
line; the logs go to stderr.
"""

import logging
import sys
import uuid
from typing import Any

from agent.main import Api, ClaimUnavailableError, run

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


def outcome(claim: dict[str, Any]) -> str:
    """Describe where a claim stands after its run, in one line.

    Parameters
    ----------
    claim : dict[str, Any]
        The claim in full, as ``run`` returns it.

    Returns
    -------
    str
        The claim ID, its status, and its decision, payout and payment if any.

    Examples
    --------
    >>> outcome({"claim_id": "CLM-1001", "status": "waiting", "decision": None})
    'CLM-1001  waiting  no decision'
    """
    decision = claim["decision"]
    line = f"{claim['claim_id']}  {claim['status']}"
    if decision is None:
        return f"{line}  no decision"
    line = f"{line}  {decision['decision']}"
    if decision["decision"] == "approve":
        payment = claim["payment_state"] or "not paid"
        line = f"{line} ${decision['payout']:,.2f}  {payment}"
    return line


def main(claim_ids: list[str]) -> int:
    """Work the given claims one at a time, or every waiting claim if none are given.

    Parameters
    ----------
    claim_ids : list[str]
        The claims to work, or an empty list for every waiting claim.

    Returns
    -------
    int
        The exit status: 0 if every claim could be worked, 1 if any couldn't.
    """
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("undercover").setLevel(logging.INFO)
    status = 0
    for claim_id in claim_ids or waiting_claims():
        thread_id = f"{claim_id}-{uuid.uuid4().hex[:8]}"
        try:
            claim = run(claim_id, thread_id)
        except ClaimUnavailableError as error:
            print(f"{claim_id}  not worked: {error}")
            status = 1
            continue
        except Exception as error:
            # One claim's failure, such as a model that stays unavailable,
            # shouldn't stop the rest of the queue being worked.
            logger.exception(
                "agent.run.failed claim_id=%s thread_id=%s", claim_id, thread_id
            )
            name = type(error).__name__
            print(f"{claim_id}  not worked: the run failed with {name} (see the log)")
            status = 1
            continue
        print(outcome(claim))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
