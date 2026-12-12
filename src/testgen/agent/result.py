from dataclasses import dataclass, field
from enum import StrEnum

from testgen.llm import Message, Usage


class RunStatus(StrEnum):
    """How an agent run ended. Step 8 adds BUDGET, TIMEOUT and ERROR."""

    DONE = "done"
    MAX_ITER = "max_iter"


@dataclass(frozen=True, slots=True)
class RunResult:
    """Outcome of one agent run."""

    status: RunStatus
    text: str
    iterations: int
    usage: Usage
    messages: list[Message] = field(default_factory=list)
