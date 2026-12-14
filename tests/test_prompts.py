"""The system prompt: required sections, and worked examples that really compile and pass."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from testgen.prompts import load_system_prompt

PROMPT = load_system_prompt()
needs_go = pytest.mark.skipif(shutil.which("go") is None, reason="needs a Go toolchain")


def examples() -> list[tuple[str, dict[str, str]]]:
    """Each '### Example' section as (title, {filename: source}), named by each block's first-line comment."""
    sections = re.split(r"^### ", PROMPT, flags=re.MULTILINE)[1:]
    found = []
    for section in sections:
        title = section.splitlines()[0]
        blocks = re.findall(r"```go\n(.*?)```", section, flags=re.DOTALL)
        found.append((title, {b.splitlines()[0].removeprefix("// ").strip(): b for b in blocks}))
    return found


def test_prompt_is_written() -> None:
    assert PROMPT.strip()
    assert "TODO" not in PROMPT


@pytest.mark.parametrize(
    "heading", ["## Workflow", "## Rules", "## Black-box or white-box", "## Conventions", "## When to stop"]
)
def test_prompt_has_section(heading: str) -> None:
    assert heading in PROMPT


def test_prompt_states_the_stop_condition() -> None:
    stop = PROMPT.split("## When to stop", 1)[1]
    assert "coverage" in stop
    assert "no more tool calls" in stop.lower()


def test_prompt_has_two_examples_with_source_and_test() -> None:
    found = examples()
    assert len(found) == 2
    for title, files in found:
        assert any(n.endswith("_test.go") for n in files), title
        assert any(not n.endswith("_test.go") for n in files), title


def test_examples_do_not_leak_targets() -> None:
    targets = Path(__file__).parent.parent / "targets"
    names = {p.parent.name for p in targets.rglob("go.mod")}
    for _, files in examples():
        for source in files.values():
            package = re.search(r"^package (\w+)", source, flags=re.MULTILINE)
            assert package is not None
            assert package.group(1).removesuffix("_test") not in names


@needs_go
@pytest.mark.parametrize(("title", "files"), examples(), ids=[t for t, _ in examples()])
def test_example_compiles_passes_and_covers_everything(
    tmp_path: Path, title: str, files: dict[str, str]
) -> None:
    source = next(s for n, s in files.items() if not n.endswith("_test.go"))
    package = re.search(r"^package (\w+)", source, flags=re.MULTILINE)
    assert package is not None
    (tmp_path / "go.mod").write_text(f"module example.com/{package.group(1)}\n\ngo 1.22\n")
    for name, body in files.items():
        (tmp_path / name).write_text(body)

    fmt = subprocess.run(["gofmt", "-l", "."], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert fmt.stdout == "", f"not gofmt-formatted: {fmt.stdout}"
    vet = subprocess.run(["go", "vet", "./..."], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert vet.returncode == 0, vet.stdout + vet.stderr
    test = subprocess.run(
        ["go", "test", "-cover", "./..."], cwd=tmp_path, capture_output=True, text=True, timeout=120
    )
    assert test.returncode == 0, test.stdout + test.stderr
    assert "coverage: 100.0% of statements" in test.stdout
