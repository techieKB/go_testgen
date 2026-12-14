import tempfile
from pathlib import Path
from typing import ClassVar

from pydantic import Field

from testgen.tools.base import RootedTool, ToolInput
from testgen.tools.guards import GuardError, resolve_inside
from testgen.tools.sandbox import OUT_DIR, LocalRunner, Runner

DEFAULT_TIMEOUT = 120.0


class RunTestsInput(ToolInput):
    pkg: str = Field(default="./...", description="Go package pattern to test, relative to the package root.")


class RunTests(RootedTool[RunTestsInput]):
    name: ClassVar[str] = "run_tests"
    description: ClassVar[str] = (
        "Run go test with coverage on the package under test. "
        "Returns the test output and the total statement coverage."
    )
    input_model: ClassVar[type[RunTestsInput]] = RunTestsInput

    def __init__(self, root: Path, runner: Runner | None = None, timeout: float = DEFAULT_TIMEOUT) -> None:
        super().__init__(root)
        self.runner: Runner = runner or LocalRunner()
        self.timeout = timeout

    async def execute(self, args: RunTestsInput) -> str:
        self._check_pkg(args.pkg)
        # go's own deadline fires first, so the output names the test that hung.
        go_timeout = max(1, int(self.timeout * 0.8))
        cmd = ["go", "test", f"-timeout={go_timeout}s", f"-coverprofile={OUT_DIR}/cover.out", args.pkg]

        # The profile goes to a temp dir outside the package: the sandbox mounts the package read-only.
        with tempfile.TemporaryDirectory(prefix="testgen-out-") as tmp:
            outdir = Path(tmp)
            result = await self.runner.run(cmd, workdir=self.root, outdir=outdir, timeout=self.timeout)
            profile = outdir / "cover.out"
            total = coverage_from_profile(profile.read_text()) if profile.exists() else None

        if result.timed_out:
            summary = f"go test did not finish within {self.timeout:g}s and was killed (FAIL)"
        else:
            status = "PASS" if result.exit_code == 0 else "FAIL"
            summary = f"go test exit code {result.exit_code} ({status})"
            if total is not None:
                summary += f"\ntotal coverage: {total:.1f}%"
        return f"{result.output.rstrip()}\n\n{summary}"

    def _check_pkg(self, pkg: str) -> None:
        """Allow only relative package directories under root, optionally ending in /..."""
        if pkg.startswith("-"):
            raise GuardError(f"package pattern {pkg!r} looks like a flag")
        base = pkg.removesuffix("...").removesuffix("/") or "."
        if not resolve_inside(self.root, base).is_dir():
            raise GuardError(f"package pattern {pkg!r} is not a directory in the package")


def coverage_from_profile(profile: str) -> float | None:
    """Percentage of statements covered in a `go test -coverprofile` file, or None if it has none.

    Each line after the mode header is `file:start,end numStatements hitCount`. A block can appear
    more than once; it counts as covered if any of its lines has a hit count above zero.
    """
    blocks: dict[str, tuple[int, bool]] = {}
    for line in profile.splitlines():
        parts = line.split()
        if len(parts) != 3 or line.startswith("mode:"):
            continue
        block, statements, hits = parts
        try:
            n, covered = int(statements), int(hits) > 0
        except ValueError:
            continue
        _, seen = blocks.get(block, (n, False))
        blocks[block] = (n, seen or covered)
    total = sum(n for n, _ in blocks.values())
    if total == 0:
        return None
    return 100 * sum(n for n, covered in blocks.values() if covered) / total
