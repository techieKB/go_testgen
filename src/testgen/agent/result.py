from dataclasses import dataclass, field
from enum import StrEnum

from testgen.llm import Message, Usage


class RunStatus(StrEnum):
    """How an agent run ended."""

    DONE = "done"
    MAX_ITER = "max_iter"
    TIMEOUT = "timeout"
    BUDGET = "budget"
    ERROR = "error"
    REJECTED = "rejected"  # the reviewer still rejected the tests after the last review round


@dataclass(frozen=True, slots=True)
class RunResult:
    """Outcome of one agent run."""

    status: RunStatus
    text: str
    iterations: int
    usage: Usage
    messages: list[Message] = field(default_factory=list)
    detail: str = ""  # why the run stopped, or a note about the review
    cost_usd: float | None = None  # None when the model has no price
