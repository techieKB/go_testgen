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


@dataclass(frozen=True, slots=True)
class RunResult:
    """Outcome of one agent run."""

    status: RunStatus
    text: str
    iterations: int
    usage: Usage
    messages: list[Message] = field(default_factory=list)
    detail: str = ""  # why the run stopped, for BUDGET and ERROR
    cost_usd: float | None = None  # None when the model has no price
