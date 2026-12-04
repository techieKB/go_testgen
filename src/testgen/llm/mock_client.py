from collections import deque
from dataclasses import dataclass, field

from testgen.llm.request import Request
from testgen.llm.response import Response


class MockExhaustedError(RuntimeError):
    """MockClient was called more times than it has scripted replies."""


@dataclass
class MockClient:
    """Scripted Client for tests: returns replies in order, records every request."""

    replies: list[Response]
    calls: list[Request] = field(default_factory=list)
    _queue: deque[Response] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._queue = deque(self.replies)

    async def complete(self, req: Request) -> Response:
        self.calls.append(req)
        if not self._queue:
            raise MockExhaustedError(
                f"MockClient has no reply left for call #{len(self.calls)} ({len(self.replies)} scripted)"
            )
        return self._queue.popleft()
