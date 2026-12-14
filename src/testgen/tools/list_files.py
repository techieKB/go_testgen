from typing import ClassVar

from pydantic import Field

from testgen.tools.base import RootedTool, ToolInput
from testgen.tools.guards import GuardError, resolve_inside


class ListFilesInput(ToolInput):
    dir: str = Field(default=".", description="Directory to list, relative to the package root.")


class ListFiles(RootedTool[ListFilesInput]):
    name: ClassVar[str] = "list_files"
    description: ClassVar[str] = "List the files in a directory of the Go package under test."
    input_model: ClassVar[type[ListFilesInput]] = ListFilesInput

    async def execute(self, args: ListFilesInput) -> str:
        directory = resolve_inside(self.root, args.dir)
        if not directory.is_dir():
            raise GuardError(f"{args.dir!r} is not a directory")
        names = sorted(p.name + "/" if p.is_dir() else p.name for p in directory.iterdir())
        return "\n".join(names)
