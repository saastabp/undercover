"""Work the claims queue from the command line.

``uv run -m agent`` works every waiting claim, oldest first, and
``uv run -m agent CLM-1001`` works one claim. Each claim's outcome is printed on one
line; the logs go to stderr.
"""

import logging
import sys
import uuid

from agent.main import Api, ClaimUnavailableError, report, run, segment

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


def main(claim_ids: list[str]) -> int:
    """Work the given claims one at a time, or every waiting claim if none are given.

    Parameters
    ----------
    claim_ids : list[str]
        The claims to work, or an empty list for every waiting claim.

    Returns
    -------
    int
        The exit status: 0 if every claim was decided, 1 if any wasn't.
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
        except Exception:
            # One claim's failure, such as a model that stays unavailable,
            # shouldn't stop the rest of the queue being worked. The runner has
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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
