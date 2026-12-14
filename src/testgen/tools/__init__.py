"""Tools the agent can call, and the registry that dispatches to them."""

from pathlib import Path
from typing import Any

from testgen.tools.base import RootedTool, Tool, ToolInput
from testgen.tools.guards import GuardError
from testgen.tools.list_files import ListFiles
from testgen.tools.read_file import ReadFile
from testgen.tools.registry import ToolRegistry
from testgen.tools.run_tests import RunTests, coverage_from_profile
from testgen.tools.sandbox import DockerRunner, ExecResult, LocalRunner, Runner
from testgen.tools.write_test_file import WriteTestFile


def default_tools(root: Path, runner: Runner | None = None, test_timeout: float = 120.0) -> list[Tool[Any]]:
    """The 4 tools from the plan, all working inside the package at root.

    run_tests uses runner (default: LocalRunner, which does not isolate anything).
    """
    return [ListFiles(root), ReadFile(root), WriteTestFile(root), RunTests(root, runner, test_timeout)]


__all__ = [
    "DockerRunner",
    "ExecResult",
    "LocalRunner",
    "Runner",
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
    "coverage_from_profile",
]
