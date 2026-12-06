from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError

from testgen.llm import ToolCall, ToolResult, ToolSpec
from testgen.tools.base import Tool


class ToolRegistry:
    """Looks up tools by name and turns every outcome, including failures, into a ToolResult.

    Failures become is_error results instead of exceptions, so the model sees them and can fix its call.
    """

    def __init__(self, tools: Iterable[Tool[Any]]) -> None:
        self._tools: dict[str, Tool[Any]] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise ValueError(f"duplicate tool name {tool.name!r}")
            self._tools[tool.name] = tool

    def specs(self) -> list[ToolSpec]:
        return [tool.spec() for tool in self._tools.values()]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        tool = self._tools.get(call.name)
        if tool is None:
            known = ", ".join(self._tools)
            return _error(call, f"unknown tool {call.name!r}; available tools: {known}")
        try:
            args = tool.parse(call.args)
        except ValidationError as e:
            return _error(call, f"invalid arguments for {call.name}: {e}")
        try:
            content = await tool.execute(args)
        except Exception as e:
            return _error(call, f"{call.name} failed: {type(e).__name__}: {e}")
        return ToolResult(tool_call_id=call.id, content=content)


def _error(call: ToolCall, message: str) -> ToolResult:
    return ToolResult(tool_call_id=call.id, content=message, is_error=True)
