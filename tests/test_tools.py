"""Behaviour of the 4 tools, run with the local runner."""

import shutil
from pathlib import Path

import pytest

from testgen.tools import ListFiles, ReadFile, RunTests, WriteTestFile, coverage_from_profile
from testgen.tools.list_files import ListFilesInput
from testgen.tools.read_file import ReadFileInput
from testgen.tools.run_tests import RunTestsInput
from testgen.tools.write_test_file import WriteTestFileInput

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"
needs_go = pytest.mark.skipif(shutil.which("go") is None, reason="needs a Go toolchain")


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    dest = tmp_path / "strutil"
    shutil.copytree(TOY, dest, ignore=shutil.ignore_patterns("coverage*"))
    return dest


async def test_list_files_names_package_files(pkg: Path) -> None:
    out = await ListFiles(pkg).execute(ListFilesInput(dir="."))
    assert "strutil.go" in out
    assert "go.mod" in out


async def test_read_file_returns_source(pkg: Path) -> None:
    out = await ReadFile(pkg).execute(ReadFileInput(path="strutil.go"))
    assert out == (pkg / "strutil.go").read_text()


async def test_write_test_file_creates_file(pkg: Path) -> None:
    content = "package strutil\n"
    await WriteTestFile(pkg).execute(WriteTestFileInput(path="strutil_test.go", content=content))
    assert (pkg / "strutil_test.go").read_text() == content


PASSING_TEST = """package strutil

import "testing"

func TestReverse(t *testing.T) {
	if got := Reverse("abc"); got != "cba" {
		t.Fatalf("Reverse = %q", got)
	}
}
"""

FAILING_TEST = """package strutil

import "testing"

func TestReverse(t *testing.T) {
	if got := Reverse("abc"); got != "abc" {
		t.Fatalf("Reverse = %q", got)
	}
}
"""


@needs_go
async def test_run_tests_reports_pass_and_coverage(pkg: Path) -> None:
    (pkg / "strutil_test.go").write_text(PASSING_TEST)

    out = await RunTests(pkg).execute(RunTestsInput())

    assert "ok" in out
    assert "coverage" in out.lower()
    assert "%" in out


@needs_go
async def test_run_tests_reports_failure_output(pkg: Path) -> None:
    (pkg / "strutil_test.go").write_text(FAILING_TEST)

    out = await RunTests(pkg).execute(RunTestsInput())

    assert "FAIL" in out
    assert 'Reverse = "cba"' in out


@needs_go
async def test_run_tests_reports_compile_errors(pkg: Path) -> None:
    (pkg / "strutil_test.go").write_text("package strutil\n\nfunc TestX(t *testing.T) {}\n")

    out = await RunTests(pkg).execute(RunTestsInput())

    assert "FAIL" in out
    assert "undefined" in out


def test_coverage_from_profile_counts_covered_statements() -> None:
    profile = (
        "mode: set\n"
        "example.com/strutil/strutil.go:15.31,17.50 2 1\n"
        "example.com/strutil/strutil.go:17.50,19.3 1 0\n"
        "example.com/strutil/strutil.go:25.30,27.10 3 1\n"
        "example.com/strutil/strutil.go:27.10,29.3 2 0\n"
    )
    assert coverage_from_profile(profile) == 62.5


def test_coverage_from_profile_counts_each_block_once() -> None:
    profile = "mode: count\na.go:1.1,2.2 4 0\na.go:1.1,2.2 4 3\nb.go:1.1,2.2 4 0\n"
    assert coverage_from_profile(profile) == 50.0


@pytest.mark.parametrize("profile", ["", "mode: set\n", "not a profile\n"])
def test_coverage_from_profile_without_statements(profile: str) -> None:
    assert coverage_from_profile(profile) is None


async def test_run_tests_leaves_no_files_in_package(pkg: Path) -> None:
    before = sorted(p.name for p in pkg.iterdir())
    await RunTests(pkg).execute(RunTestsInput())
    assert sorted(p.name for p in pkg.iterdir()) == before
