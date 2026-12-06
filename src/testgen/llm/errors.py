class LLMError(Exception):
    """A model call failed. Adapters translate provider errors into this.

    `retryable` tells the retry wrapper (step 12) whether trying again can help:
    true for rate limits, server errors and connection failures, false for bad requests.
    """

    def __init__(self, message: str, *, retryable: bool, status_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code
