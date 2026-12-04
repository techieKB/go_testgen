from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Output of running one ToolCall, sent back to the model."""

    tool_call_id: str
    content: str
    is_error: bool = False
