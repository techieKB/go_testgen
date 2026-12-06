from typing import ClassVar

from pydantic import BaseModel, Field

from testgen.tools.base import RootedTool


class WriteTestFileInput(BaseModel):
    path: str = Field(description="Test file to write, relative to the package root. Must end in _test.go.")
    content: str = Field(description="Full Go source of the test file.")


class WriteTestFile(RootedTool[WriteTestFileInput]):
    name: ClassVar[str] = "write_test_file"
    description: ClassVar[str] = (
        "Create or replace a Go test file (*_test.go) in the package under test. "
        "Write the whole file every time."
    )
    input_model: ClassVar[type[WriteTestFileInput]] = WriteTestFileInput

    async def execute(self, args: WriteTestFileInput) -> str:
        target = self.root / args.path
        target.write_text(args.content, encoding="utf-8")
        return f"wrote {args.path} ({len(args.content)} bytes)"
