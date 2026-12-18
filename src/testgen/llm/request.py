from dataclasses import dataclass, field
from typing import Any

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
    # JSON Schema the reply text must match. Adapters enforce it their own way (Ollama: `format`).
    response_format: dict[str, Any] | None = None
