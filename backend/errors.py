"""The error for a request that the rules refuse."""


class RuleError(Exception):
    """A request that the rules refuse, for a claim or for a run.

    The backend answers it with its status code, and its detail as the body's
    ``detail``.

    Parameters
    ----------
    status_code : int
        The HTTP status that fits the refusal: 403, 404 or 409.
    detail : str
        Why the request was refused, in plain words.
    """

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
