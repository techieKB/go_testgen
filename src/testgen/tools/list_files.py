from typing import ClassVar

from pydantic import BaseModel, Field

from testgen.tools.base import RootedTool


class ListFilesInput(BaseModel):
    dir: str = Field(default=".", description="Directory to list, relative to the package root.")


class ListFiles(RootedTool[ListFilesInput]):
    name: ClassVar[str] = "list_files"
    description: ClassVar[str] = "List the files in a directory of the Go package under test."
    input_model: ClassVar[type[ListFilesInput]] = ListFilesInput

    async def execute(self, args: ListFilesInput) -> str:
        directory = self.root / args.dir
        names = sorted(p.name + "/" if p.is_dir() else p.name for p in directory.iterdir())
        return "\n".join(names)
