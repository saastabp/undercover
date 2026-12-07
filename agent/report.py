"""The text the agents and the command line show: reports, notes and failures."""

from agent.api import APPROVE, LEFT_FOR_HANDLER, Claim

# A failed run's reason when the agent finished without recording a decision.
NO_DECISION = "The run ended without a decision"
# How often a claim's runs failed, in words, where a number reads badly.
_IN_WORDS = {1: "once", 2: "twice"}


def usd(amount: float) -> str:
    """Write an amount of money in US dollars.

    Parameters
    ----------
    amount : float
        The amount.

    Returns
    -------
    str
        The amount with a dollar sign, thousands separators and cents.

    Examples
    --------
    >>> usd(2440)
    '$2,440.00'
    """
    return f"${amount:,.2f}"


def claim_count(count: int) -> str:
    """Write a number of claims, with "claim" for one and "claims" for any other.

    Parameters
    ----------
    count : int
        The number of claims.

    Returns
    -------
    str
        The number and the noun.

    Examples
    --------
    >>> claim_count(1)
    '1 claim'
    >>> claim_count(5)
    '5 claims'
    """
    noun = "claim" if count == 1 else "claims"
    return f"{count} {noun}"


def failure(error: BaseException) -> str:
    """Say what stopped a run, naming the error or the interruption.

    Parameters
    ----------
    error : BaseException
        What stopped the run: an error, or an interruption such as Ctrl-C.

    Returns
    -------
    str
        The reason, for a failed run or a run's summary.

    Examples
    --------
    >>> failure(RuntimeError("The model is unavailable"))
    'The run failed with RuntimeError: The model is unavailable'
    >>> failure(KeyboardInterrupt())
    'The run was stopped by KeyboardInterrupt'
    """
    name = type(error).__name__
    if not isinstance(error, Exception):
        return f"The run was stopped by {name}"
    return f"The run failed with {name}: {error}"


def opening_note(thread_id: str) -> str:
    """Write the note that starts a claim's run.

    Parameters
    ----------
    thread_id : str
        The run's thread ID.

    Returns
    -------
    str
        The note, such as ``Run CLM-1001-3f9a0c1e started``.
    """
    return f"Run {thread_id} started"


def closing_note(thread_id: str) -> str:
    """Write the note that ends every claim's run, however it ended.

    The dashboard's claim page matches this text exactly, with the step's own
    thread ID, to know the run is over and stop refreshing.

    Parameters
    ----------
    thread_id : str
        The run's thread ID.

    Returns
    -------
    str
        The note, such as ``Run CLM-1001-3f9a0c1e ended``.
    """
    return f"Run {thread_id} ended"


def released(reason: str, claim: Claim) -> str:
    """Say why a run failed and where that leaves its claim.

    Parameters
    ----------
    reason : str
        Why the run failed.
    claim : Claim
        The claim after its release: waiting, or left for a handler.

    Returns
    -------
    str
        The note recorded on the claim.

    Examples
    --------
    >>> released(NO_DECISION, {
    ...     "claim_id": "CLM-1001",
    ...     "status": "waiting",
    ...     "decision": None,
    ...     "payment_state": None,
    ...     "failed_runs": [{"reason": NO_DECISION}],
    ... })
    'The run ended without a decision. The claim is back in the queue.'
    """
    if claim["status"] == LEFT_FOR_HANDLER:
        failed = _times(len(claim["failed_runs"]))
        return f"{reason}. The claim has failed {failed}, so it is left for a handler."
    return f"{reason}. The claim is back in the queue."


def not_worked(claim_id: str, reason: str) -> str:
    """Report a claim that wasn't worked, in one line.

    Parameters
    ----------
    claim_id : str
        The claim.
    reason : str
        Why it wasn't worked.

    Returns
    -------
    str
        The report, such as ``CLM-1001  not worked: Claim CLM-1001 is decided,
        not waiting``.
    """
    return f"{claim_id}  not worked: {reason}"


def report(claim: Claim) -> str:
    """Describe where a claim stands after its run, in one line.

    Two readers rely on it. The handlers read it on the command line, and the
    queue agent reads it as ``work_claim``'s result. ``backend/instructions/
    queue.md`` tells the queue agent what to do from its wording: the status of a
    decision, "back in the queue for one more try", "left for a handler" and,
    from ``not_worked()``, "not worked". Change those words and the instructions
    must change with them.

    Parameters
    ----------
    claim : Claim
        The claim in full, as the backend's ``get_claim`` returns it.

    Returns
    -------
    str
        The claim ID and its status, then its decision, payout and payment, or
        why its latest run failed and what happens to it next.

    Examples
    --------
    >>> report({
    ...     "claim_id": "CLM-1001",
    ...     "status": "decided",
    ...     "decision": {"decision": "approve", "payout": 420.0},
    ...     "payment_state": "paid",
    ...     "failed_runs": [],
    ... })
    'CLM-1001  decided  approve $420.00  paid'
    """
    line = f"{claim['claim_id']}  {claim['status']}"
    decision = claim["decision"]
    if decision is None:
        failed = claim["failed_runs"]
        reason = failed[-1]["reason"] if failed else "No decision"
        if claim["status"] == LEFT_FOR_HANDLER:
            left = f"It has failed {_times(len(failed))}, so it is left for a handler"
            return f"{line}  {reason}. {left}"
        return f"{line}  {reason}. It is back in the queue for one more try"
    line = f"{line}  {decision['decision']}"
    if decision["decision"] == APPROVE:
        payment = claim["payment_state"] or "not paid"
        line = f"{line} {usd(decision['payout'])}  {payment}"
    return line


def _times(count: int) -> str:
    """Say how many times something happened: once, twice, or a number of times."""
    return _IN_WORDS.get(count, f"{count} times")
