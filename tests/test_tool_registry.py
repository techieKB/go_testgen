import asyncio
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import BaseModel

from testgen.llm import ToolCall
from testgen.tools import Tool, ToolRegistry, default_tools


class EchoInput(BaseModel):
    text: str
    times: int = 1


class EchoTool(Tool[EchoInput]):
    name: ClassVar[str] = "echo"
    description: ClassVar[str] = "Repeat text."
    input_model: ClassVar[type[EchoInput]] = EchoInput

    async def execute(self, args: EchoInput) -> str:
        return args.text * args.times


class BoomTool(Tool[EchoInput]):
    name: ClassVar[str] = "boom"
    description: ClassVar[str] = "Always fails."
    input_model: ClassVar[type[EchoInput]] = EchoInput

    async def execute(self, args: EchoInput) -> str:
        raise RuntimeError("kaboom")


def test_spec_comes_from_input_model() -> None:
    spec = EchoTool().spec()
    assert spec.name == "echo"
    assert spec.description == "Repeat text."
    assert spec.input_schema["properties"].keys() == {"text", "times"}
    assert spec.input_schema["required"] == ["text"]


def test_registry_lists_specs_in_registration_order() -> None:
    registry = ToolRegistry([EchoTool(), BoomTool()])
    assert [s.name for s in registry.specs()] == ["echo", "boom"]


def test_duplicate_names_are_rejected() -> None:
    with pytest.raises(ValueError, match="echo"):
        ToolRegistry([EchoTool(), EchoTool()])


async def test_dispatch_runs_tool_and_keeps_call_id() -> None:
    registry = ToolRegistry([EchoTool()])

    result = await registry.dispatch(ToolCall(id="c1", name="echo", args={"text": "ab", "times": 2}))

    assert result.tool_call_id == "c1"
    assert result.content == "abab"
    assert result.is_error is False


async def test_unknown_tool_is_an_error_result() -> None:
    registry = ToolRegistry([EchoTool()])

    result = await registry.dispatch(ToolCall(id="c1", name="nope", args={}))

    assert result.is_error
    assert "nope" in result.content
    assert "echo" in result.content


async def test_invalid_args_are_an_error_result() -> None:
    registry = ToolRegistry([EchoTool()])

    result = await registry.dispatch(ToolCall(id="c1", name="echo", args={"times": 2}))

    assert result.is_error
    assert "text" in result.content


async def test_tool_exception_is_an_error_result() -> None:
    registry = ToolRegistry([BoomTool()])

    result = await registry.dispatch(ToolCall(id="c1", name="boom", args={"text": "x"}))

    assert result.is_error
    assert "kaboom" in result.content


def test_default_tools_are_the_four_from_the_plan(tmp_path: Path) -> None:
    registry = ToolRegistry(default_tools(tmp_path))
    assert [s.name for s in registry.specs()] == ["list_files", "read_file", "write_test_file", "run_tests"]


class SlowTool(Tool[EchoInput]):
    name: ClassVar[str] = "slow"
    description: ClassVar[str] = "Sleeps."
    input_model: ClassVar[type[EchoInput]] = EchoInput

    async def execute(self, args: EchoInput) -> str:
        await asyncio.sleep(30)
        return "never"


async def test_slow_tool_times_out_as_error_result() -> None:
    registry = ToolRegistry([SlowTool()], timeout=0.2)

    result = await registry.dispatch(ToolCall(id="c1", name="slow", args={"text": "x"}))

    assert result.is_error
    assert "timed out" in result.content
