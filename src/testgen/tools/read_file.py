from typing import ClassVar

from pydantic import Field

from testgen.tools.base import RootedTool, ToolInput
from testgen.tools.guards import check_readable, resolve_inside


class ReadFileInput(ToolInput):
    path: str = Field(description="File to read, relative to the package root.")


class ReadFile(RootedTool[ReadFileInput]):
    name: ClassVar[str] = "read_file"
    description: ClassVar[str] = "Read a Go source file, or go.mod, from the package under test."
    input_model: ClassVar[type[ReadFileInput]] = ReadFileInput

    async def execute(self, args: ReadFileInput) -> str:
        path = resolve_inside(self.root, args.path)
        check_readable(path)
        return path.read_text(encoding="utf-8")
