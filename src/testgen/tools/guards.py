"""Checks that keep tool calls inside the package and away from its source files.

Every tool argument comes from the model, so treat it as untrusted.
Each check raises GuardError; the registry turns that into an is_error result the model can read.
"""

import asyncio
from pathlib import Path

MAX_READ_BYTES = 200_000
MAX_OUTPUT_CHARS = 20_000


class GuardError(ValueError):
    """A tool call was refused by a guard."""


def resolve_inside(root: Path, rel: str) -> Path:
    """Return the absolute, resolved path of rel under root.

    Raise GuardError if rel is empty or absolute, or if the resolved path is outside root.
    """
    if not rel:
        raise GuardError("path must not be empty")
    if Path(rel).is_absolute():
        raise GuardError(f"path {rel!r} must be relative to the package root")
    base = root.resolve()
    # resolve() follows symlinks and collapses "..", so the check below sees the real target.
    target = (base / rel).resolve()
    if not target.is_relative_to(base):
        raise GuardError(f"path {rel!r} is outside the package")
    return target


def check_readable(path: Path) -> None:
    """Raise GuardError unless path is an existing regular .go file or go.mod of at most MAX_READ_BYTES.

    go.mod is allowed because black-box tests import the package by the module path it declares.
    """
    if path.suffix != ".go" and path.name != "go.mod":
        raise GuardError(f"{path.name!r} is not a .go file or go.mod; only those can be read")
    if not path.is_file():
        raise GuardError(f"{path.name!r} does not exist or is not a regular file")
    size = path.stat().st_size
    if size > MAX_READ_BYTES:
        raise GuardError(f"{path.name!r} is {size} bytes; the limit is {MAX_READ_BYTES}")


def check_writable(path: Path) -> None:
    """Raise GuardError unless path is a Go test file (name ends in _test.go) that may be created or replaced.

    Its directory must already exist, and the path must not be a directory.
    """
    name = path.name
    if not name.endswith("_test.go") or name == "_test.go":
        raise GuardError(f"{name!r} is not a test file; only files ending in _test.go can be written")
    if not path.parent.is_dir():
        raise GuardError(f"directory of {name!r} does not exist")
    if path.exists() and not path.is_file():
        raise GuardError(f"{name!r} exists and is not a regular file")


async def check_go_syntax(content: str) -> None:
    """Raise GuardError, including the parser's message, unless content parses as a Go source file."""
    proc = await asyncio.create_subprocess_exec(
        "gofmt",
        "-e",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate(content.encode())
    if proc.returncode != 0:
        detail = err.decode(errors="replace").replace("<standard input>", "line").strip()
        raise GuardError(f"content is not valid Go:\n{detail}")


def truncate_middle(text: str, limit: int) -> str:
    """Return text unchanged if it fits in limit characters.

    Otherwise keep its beginning and end, and replace the middle with a marker that contains
    the word "truncated" and the number of characters removed. The result is at most limit characters.
    """
    if len(text) <= limit:
        return text
    # The marker's length depends on the number in it; the guess is exact or slightly too large.
    marker = f"\n\n... [{len(text)} characters truncated] ...\n\n"
    keep = limit - len(marker)
    if keep <= 0:
        return text[:limit]
    head = keep // 2
    tail = keep - head
    dropped = len(text) - head - tail
    marker = f"\n\n... [{dropped} characters truncated] ...\n\n"
    return text[:head] + marker + text[len(text) - tail :]
