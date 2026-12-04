from typing import Protocol, runtime_checkable

from testgen.llm.request import Request
from testgen.llm.response import Response


@runtime_checkable
class Client(Protocol):
    """Provider-neutral model client. The agent loop depends only on this."""

    async def complete(self, req: Request) -> Response: ...
