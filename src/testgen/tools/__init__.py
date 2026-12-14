"""Tools the agent can call, and the registry that dispatches to them."""

from pathlib import Path
from typing import Any

from testgen.tools.base import RootedTool, Tool, ToolInput
from testgen.tools.guards import GuardError
from testgen.tools.list_files import ListFiles
from testgen.tools.read_file import ReadFile
from testgen.tools.registry import ToolRegistry
from testgen.tools.run_tests import RunTests, parse_total_coverage
from testgen.tools.write_test_file import WriteTestFile


def default_tools(root: Path) -> list[Tool[Any]]:
    """The 4 tools from the plan, all working inside the package at root."""
    return [ListFiles(root), ReadFile(root), WriteTestFile(root), RunTests(root)]


__all__ = [
    "GuardError",
    "ListFiles",
    "ReadFile",
    "RootedTool",
    "RunTests",
    "Tool",
    "ToolInput",
    "ToolRegistry",
    "WriteTestFile",
    "default_tools",
    "parse_total_coverage",
]
