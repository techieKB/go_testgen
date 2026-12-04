from dataclasses import dataclass, field

from testgen.llm.stop_reason import StopReason
from testgen.llm.tool_call import ToolCall
from testgen.llm.usage import Usage


@dataclass(frozen=True, slots=True)
class Response:
    """One model reply."""

    stop_reason: StopReason
    usage: Usage
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
