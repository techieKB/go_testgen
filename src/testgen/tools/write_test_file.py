import os
from typing import ClassVar

from pydantic import Field

from testgen.tools.base import RootedTool, ToolInput
from testgen.tools.guards import check_go_syntax, check_writable, resolve_inside


class WriteTestFileInput(ToolInput):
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
        target = resolve_inside(self.root, args.path)
        check_writable(target)
        await check_go_syntax(args.content)
        # O_NOFOLLOW: refuse if a symlink appeared at target after the checks above.
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(args.content)
        return f"wrote {args.path} ({len(args.content)} bytes)"
