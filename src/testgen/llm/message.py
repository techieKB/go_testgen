from dataclasses import dataclass, field

from testgen.llm.role import Role
from testgen.llm.tool_call import ToolCall
from testgen.llm.tool_result import ToolResult


@dataclass(frozen=True, slots=True)
class Message:
    """One conversation turn.

    Assistant turns carry text and/or tool_calls; user turns carry text and/or tool_results.
    """

    role: Role
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
