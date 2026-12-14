"""RunTests with a fake runner: what it asks the sandbox to run and how it reports results."""

from pathlib import Path

import pytest

from testgen.tools import RunTests
from testgen.tools.run_tests import RunTestsInput
from testgen.tools.sandbox import OUT_DIR, ExecResult


class FakeRunner:
    def __init__(self, result: ExecResult, profile: str | None = None) -> None:
        self.result = result
        self.profile = profile
        self.cmds: list[list[str]] = []
        self.timeouts: list[float] = []
        self.outdirs: list[Path] = []

    async def run(self, cmd: list[str], *, workdir: Path, outdir: Path, timeout: float) -> ExecResult:
        self.cmds.append(cmd)
        self.timeouts.append(timeout)
        self.outdirs.append(outdir)
        if self.profile is not None:
            (outdir / "cover.out").write_text(self.profile)
        return self.result


PROFILE = "mode: set\na.go:1.1,2.2 3 1\na.go:3.1,4.2 1 0\n"


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    (tmp_path / "go.mod").write_text("module example.com/x\n")
    return tmp_path


async def test_runs_go_test_with_timeout_and_profile_in_out_dir(pkg: Path) -> None:
    runner = FakeRunner(ExecResult(exit_code=0, output="ok"), profile=PROFILE)

    await RunTests(pkg, runner=runner, timeout=100).execute(RunTestsInput(pkg="./..."))

    [cmd] = runner.cmds
    assert cmd[:2] == ["go", "test"]
    assert f"-coverprofile={OUT_DIR}/cover.out" in cmd
    assert any(a.startswith("-timeout=") for a in cmd)
    assert cmd[-1] == "./..."
    assert runner.timeouts == [100]


async def test_go_timeout_is_shorter_than_runner_timeout(pkg: Path) -> None:
    runner = FakeRunner(ExecResult(exit_code=0, output="ok"))

    await RunTests(pkg, runner=runner, timeout=100).execute(RunTestsInput())

    go_timeout = next(a for a in runner.cmds[0] if a.startswith("-timeout="))
    assert int(go_timeout.removeprefix("-timeout=").removesuffix("s")) < 100


async def test_reports_pass_and_coverage(pkg: Path) -> None:
    runner = FakeRunner(ExecResult(exit_code=0, output="ok  example.com/x"), profile=PROFILE)

    out = await RunTests(pkg, runner=runner).execute(RunTestsInput())

    assert "ok  example.com/x" in out
    assert "PASS" in out
    assert "total coverage: 75.0%" in out


async def test_reports_timeout(pkg: Path) -> None:
    runner = FakeRunner(ExecResult(exit_code=-9, output="=== RUN TestHang", timed_out=True))

    out = await RunTests(pkg, runner=runner, timeout=30).execute(RunTestsInput())

    assert "=== RUN TestHang" in out
    assert "killed" in out
    assert "FAIL" in out
    assert "coverage" not in out.lower()


async def test_out_dir_is_removed_afterwards(pkg: Path) -> None:
    runner = FakeRunner(ExecResult(exit_code=0, output="ok"), profile=PROFILE)

    await RunTests(pkg, runner=runner).execute(RunTestsInput())

    [outdir] = runner.outdirs
    assert not outdir.exists()
    assert not outdir.is_relative_to(pkg)
