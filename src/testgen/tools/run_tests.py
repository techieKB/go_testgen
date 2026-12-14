import asyncio
import tempfile
from pathlib import Path
from typing import ClassVar

from pydantic import Field

from testgen.tools.base import RootedTool, ToolInput
from testgen.tools.guards import GuardError, resolve_inside


class RunTestsInput(ToolInput):
    pkg: str = Field(default="./...", description="Go package pattern to test, relative to the package root.")


class RunTests(RootedTool[RunTestsInput]):
    name: ClassVar[str] = "run_tests"
    description: ClassVar[str] = (
        "Run go test with coverage on the package under test. "
        "Returns the test output and the total statement coverage."
    )
    input_model: ClassVar[type[RunTestsInput]] = RunTestsInput

    async def execute(self, args: RunTestsInput) -> str:
        self._check_pkg(args.pkg)
        # Keep the coverage profile outside the package so it never shows up in list_files.
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "cover.out"
            exit_code, output = await _run(
                ["go", "test", f"-coverprofile={profile}", args.pkg], cwd=self.root
            )
            status = "PASS" if exit_code == 0 else "FAIL"
            summary = f"go test exit code {exit_code} ({status})"

            if profile.exists():
                _, func_output = await _run(["go", "tool", "cover", f"-func={profile}"], cwd=self.root)
                total = parse_total_coverage(func_output)
                if total is not None:
                    summary += f"\ntotal coverage: {total:.1f}%"

        return f"{output.rstrip()}\n\n{summary}"

    def _check_pkg(self, pkg: str) -> None:
        """Allow only relative package directories under root, optionally ending in /..."""
        if pkg.startswith("-"):
            raise GuardError(f"package pattern {pkg!r} looks like a flag")
        base = pkg.removesuffix("...").removesuffix("/") or "."
        if not resolve_inside(self.root, base).is_dir():
            raise GuardError(f"package pattern {pkg!r} is not a directory in the package")


async def _run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    """Run cmd and return its exit code and combined stdout+stderr."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode(errors="replace")


def parse_total_coverage(func_output: str) -> float | None:
    """Return the total coverage percentage from `go tool cover -func` output, or None if absent."""
    for line in func_output.splitlines():
        if line.startswith("total:"):
            return float(line.split()[-1].rstrip("%"))
    return None
