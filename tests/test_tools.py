"""Behaviour of the 4 tools. These fail until the TODO bodies in src/testgen/tools/ are written."""

import shutil
from pathlib import Path

import pytest

from testgen.tools import ListFiles, ReadFile, RunTests, WriteTestFile, parse_total_coverage
from testgen.tools.list_files import ListFilesInput
from testgen.tools.read_file import ReadFileInput
from testgen.tools.run_tests import RunTestsInput
from testgen.tools.write_test_file import WriteTestFileInput

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"
needs_go = pytest.mark.skipif(shutil.which("go") is None, reason="needs a Go toolchain")


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    dest = tmp_path / "strutil"
    shutil.copytree(TOY, dest)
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


def test_parse_total_coverage() -> None:
    func_output = (
        "example.com/strutil/strutil.go:15:\tReverse\t\t100.0%\n"
        "example.com/strutil/strutil.go:25:\tIsPalindrome\t0.0%\n"
        "total:\t\t\t\t\t(statements)\t\t37.5%\n"
    )
    assert parse_total_coverage(func_output) == 37.5


def test_parse_total_coverage_without_total_line() -> None:
    assert parse_total_coverage("no coverage here\n") is None
