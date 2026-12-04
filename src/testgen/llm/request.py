from dataclasses import dataclass, field

from testgen.llm.message import Message
from testgen.llm.tool_spec import ToolSpec


@dataclass(frozen=True, slots=True)
class Request:
    """Everything needed for one model call."""

    model: str
    system: str
    messages: list[Message]
    tools: list[ToolSpec] = field(default_factory=list)
    max_tokens: int = 4096
