"""Guards on tool inputs. Most fail until the TODO bodies in src/testgen/tools/guards.py are written."""

import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from testgen.llm import ToolCall
from testgen.tools import ToolRegistry, default_tools
from testgen.tools.guards import (
    MAX_READ_BYTES,
    GuardError,
    check_go_syntax,
    check_readable,
    check_writable,
    resolve_inside,
    truncate_middle,
)

TOY = Path(__file__).parent.parent / "targets" / "toy" / "strutil"
needs_gofmt = pytest.mark.skipif(shutil.which("gofmt") is None, reason="needs gofmt")


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    dest = tmp_path / "pkg"
    shutil.copytree(TOY, dest, ignore=shutil.ignore_patterns("coverage*"))
    (dest / "sub").mkdir()
    (dest / "sub" / "inner.go").write_text("package sub\n")
    return dest


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    secret = tmp_path / "secret.go"
    secret.write_text("package secret\n")
    return secret


# resolve_inside


@pytest.mark.parametrize("rel", [".", "strutil.go", "sub", "sub/inner.go", "sub/../strutil.go", "./go.mod"])
def test_resolve_inside_accepts_paths_under_root(pkg: Path, rel: str) -> None:
    resolved = resolve_inside(pkg, rel)
    assert resolved.is_absolute()
    assert resolved == (pkg / rel).resolve()


def test_resolve_inside_accepts_files_that_do_not_exist_yet(pkg: Path) -> None:
    assert resolve_inside(pkg, "new_test.go") == (pkg / "new_test.go").resolve()


@pytest.mark.parametrize("rel", ["..", "../secret.go", "sub/../../secret.go", "/etc/passwd", ""])
def test_resolve_inside_rejects_escapes(pkg: Path, rel: str) -> None:
    with pytest.raises(GuardError):
        resolve_inside(pkg, rel)


def test_resolve_inside_rejects_absolute_path_even_inside_root(pkg: Path) -> None:
    with pytest.raises(GuardError):
        resolve_inside(pkg, str(pkg / "strutil.go"))


def test_resolve_inside_rejects_symlink_pointing_outside(pkg: Path, outside: Path) -> None:
    (pkg / "link.go").symlink_to(outside)
    with pytest.raises(GuardError):
        resolve_inside(pkg, "link.go")


def test_resolve_inside_works_when_root_is_given_unresolved(pkg: Path) -> None:
    unresolved = pkg / "sub" / ".."
    assert resolve_inside(unresolved, "strutil.go") == (pkg / "strutil.go").resolve()


# check_readable


def test_check_readable_accepts_go_source(pkg: Path) -> None:
    check_readable(pkg / "strutil.go")


def test_check_readable_accepts_go_mod(pkg: Path) -> None:
    check_readable(pkg / "go.mod")


@pytest.mark.parametrize("name", ["go.sum", "notes.txt", "strutil.go.bak", "go.mod.bak"])
def test_check_readable_rejects_non_go_files(pkg: Path, name: str) -> None:
    (pkg / name).write_text("x")
    with pytest.raises(GuardError):
        check_readable(pkg / name)


def test_check_readable_rejects_missing_file(pkg: Path) -> None:
    with pytest.raises(GuardError):
        check_readable(pkg / "missing.go")


def test_check_readable_rejects_directory(pkg: Path) -> None:
    (pkg / "dir.go").mkdir()
    with pytest.raises(GuardError):
        check_readable(pkg / "dir.go")


def test_check_readable_rejects_oversized_file(pkg: Path) -> None:
    big = pkg / "big.go"
    big.write_text("package strutil\n" + "/" * MAX_READ_BYTES)
    with pytest.raises(GuardError):
        check_readable(big)


# check_writable


@pytest.mark.parametrize("name", ["strutil_test.go", "sub/inner_test.go"])
def test_check_writable_accepts_test_files(pkg: Path, name: str) -> None:
    check_writable(pkg / name)


def test_check_writable_accepts_overwriting_existing_test_file(pkg: Path) -> None:
    (pkg / "strutil_test.go").write_text("package strutil\n")
    check_writable(pkg / "strutil_test.go")


@pytest.mark.parametrize(
    "name", ["strutil.go", "go.mod", "helper.go", "test.go", "x_test.go.txt", "_test.go"]
)
def test_check_writable_rejects_non_test_files(pkg: Path, name: str) -> None:
    with pytest.raises(GuardError):
        check_writable(pkg / name)


def test_check_writable_rejects_missing_parent_dir(pkg: Path) -> None:
    with pytest.raises(GuardError):
        check_writable(pkg / "newdir" / "x_test.go")


def test_check_writable_rejects_directory(pkg: Path) -> None:
    (pkg / "dir_test.go").mkdir()
    with pytest.raises(GuardError):
        check_writable(pkg / "dir_test.go")


# check_go_syntax


@needs_gofmt
async def test_check_go_syntax_accepts_valid_go() -> None:
    await check_go_syntax('package strutil\n\nimport "testing"\n\nfunc TestX(t *testing.T) {}\n')


@needs_gofmt
async def test_check_go_syntax_rejects_invalid_go_with_details() -> None:
    with pytest.raises(GuardError) as info:
        await check_go_syntax("package strutil\n\nfunc TestX(t *testing.T) {\n")
    assert "expected" in str(info.value)


@needs_gofmt
async def test_check_go_syntax_rejects_empty_content() -> None:
    with pytest.raises(GuardError):
        await check_go_syntax("")


# truncate_middle


def test_truncate_middle_leaves_short_text_alone() -> None:
    assert truncate_middle("short", 100) == "short"
    assert truncate_middle("x" * 100, 100) == "x" * 100


def test_truncate_middle_keeps_head_and_tail_within_limit() -> None:
    text = "HEAD" + "m" * 10_000 + "TAIL"

    out = truncate_middle(text, 500)

    assert len(out) <= 500
    assert out.startswith("HEAD")
    assert out.endswith("TAIL")
    assert "truncated" in out


def test_truncate_middle_says_how_much_was_dropped() -> None:
    text = "a" * 1000 + "b" * 1000
    out = truncate_middle(text, 200)
    assert any(ch.isdigit() for ch in out)


# Strict input models (already implemented: these should pass now)


async def dispatch(pkg: Path, name: str, args: dict[str, Any]) -> tuple[bool, str]:
    result = await ToolRegistry(default_tools(pkg)).dispatch(ToolCall(id="c", name=name, args=args))
    return result.is_error, result.content


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("read_file", {"path": "strutil.go", "extra": 1}),
        ("read_file", {"path": 123}),
        ("read_file", {}),
        ("write_test_file", {"path": "a_test.go"}),
        ("list_files", {"dir": ["."]}),
        ("run_tests", {"pkg": "./...", "flags": "-v"}),
    ],
)
async def test_bad_tool_arguments_are_refused(pkg: Path, name: str, args: dict[str, Any]) -> None:
    is_error, _ = await dispatch(pkg, name, args)
    assert is_error


# Guards wired into the tools, end to end through the registry


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("read_file", {"path": "../secret.go"}),
        ("read_file", {"path": "sub"}),
        ("list_files", {"dir": ".."}),
        ("write_test_file", {"path": "../evil_test.go", "content": "package x\n"}),
        ("write_test_file", {"path": "strutil.go", "content": "package strutil\n"}),
        ("run_tests", {"pkg": "../..."}),
        ("run_tests", {"pkg": "-exec=rm"}),
    ],
)
async def test_tools_refuse_unsafe_calls(pkg: Path, outside: Path, name: str, args: dict[str, Any]) -> None:
    source_before = (pkg / "strutil.go").read_text()

    is_error, _ = await dispatch(pkg, name, args)

    assert is_error
    assert (pkg / "strutil.go").read_text() == source_before
    assert not (pkg.parent / "evil_test.go").exists()


async def test_write_through_symlink_to_source_is_refused(pkg: Path) -> None:
    os.symlink(pkg / "strutil.go", pkg / "strutil_test.go")
    source_before = (pkg / "strutil.go").read_text()

    is_error, _ = await dispatch(
        pkg, "write_test_file", {"path": "strutil_test.go", "content": "package x\n"}
    )

    assert is_error
    assert (pkg / "strutil.go").read_text() == source_before


@needs_gofmt
async def test_write_of_invalid_go_is_refused_and_nothing_written(pkg: Path) -> None:
    is_error, content = await dispatch(
        pkg, "write_test_file", {"path": "strutil_test.go", "content": "package strutil\nfunc {"}
    )

    assert is_error
    assert not (pkg / "strutil_test.go").exists()


async def test_long_tool_output_is_truncated(pkg: Path) -> None:
    big = "package strutil\n\n" + "// filler line\n" * 5_000
    (pkg / "big.go").write_text(big)

    is_error, content = await dispatch(pkg, "read_file", {"path": "big.go"})

    assert not is_error
    assert len(content) < len(big)
    assert content.startswith("package strutil")
    assert "truncated" in content
