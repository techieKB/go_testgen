"""Stage 1: deterministic checks on the Go syntax tree of the test files, via the goreview helper."""

import asyncio
import hashlib
import json
import os
import uuid
from importlib.resources import as_file, files
from pathlib import Path

from testgen.review.result import Finding, ReviewError

DEFAULT_CACHE = Path.home() / ".cache" / "testgen" / "bin"
_SKIP_DIRS = {"vendor", "testdata"}


def find_test_files(root: Path) -> list[Path]:
    """All *_test.go files under root, skipping vendor, testdata and hidden directories."""
    found = []
    for path in sorted(root.rglob("*_test.go")):
        parts = path.relative_to(root).parts[:-1]
        if not any(p in _SKIP_DIRS or p.startswith(".") for p in parts) and path.is_file():
            found.append(path)
    return found


async def helper_binary(cache_dir: Path | None = None) -> Path:
    """Build the goreview helper once per source version and return its path."""
    cache = cache_dir or DEFAULT_CACHE
    with as_file(files("testgen.review").joinpath("goreview")) as src:
        digest = hashlib.sha256()
        for name in ("go.mod", "main.go"):
            digest.update((src / name).read_bytes())
        binary = cache / f"goreview-{digest.hexdigest()[:12]}"
        if binary.is_file():
            return binary

        cache.mkdir(parents=True, exist_ok=True)
        # Build to a unique name, then rename: parallel eval runs never see a half-written binary.
        tmp = binary.with_name(f"{binary.name}.{uuid.uuid4().hex}.tmp")
        env = {**os.environ, "GOTOOLCHAIN": "local", "GOFLAGS": "-buildvcs=false"}
        code, out, err = await _run(["go", "build", "-o", str(tmp), "."], cwd=src, env=env, timeout=180)
        if code != 0:
            tmp.unlink(missing_ok=True)
            raise ReviewError(f"could not build the goreview helper: {err or out}")
        os.replace(tmp, binary)
        return binary


class StaticReviewer:
    """Flags tests that skip, never assert, or only check err against nil."""

    def __init__(self, root: Path, cache_dir: Path | None = None) -> None:
        self.root = root.resolve()
        self.cache_dir = cache_dir

    async def check(self) -> list[Finding]:
        tests = find_test_files(self.root)
        if not tests:
            return [Finding("", 0, "", "no-tests", "no *_test.go files were written")]

        binary = await helper_binary(self.cache_dir)
        code, out, err = await _run([str(binary), *map(str, tests)], cwd=self.root, timeout=60)
        if code == 2:
            return [Finding("", 0, "", "parse-error", f"a test file does not parse: {err.strip()}")]
        if code != 0:
            raise ReviewError(f"goreview failed with exit code {code}: {err.strip()}")
        try:
            report = json.loads(out)
        except json.JSONDecodeError as e:
            raise ReviewError(f"goreview printed invalid JSON: {e}") from e

        findings = [
            Finding(
                file=self._relative(f["file"]),
                line=f["line"],
                test=f["test"],
                rule=f["rule"],
                message=f["message"],
            )
            for f in report["findings"]
        ]
        if report["tests"] == 0:
            findings.append(Finding("", 0, "", "no-tests", "the test files contain no Test functions"))
        return findings

    def _relative(self, path: str) -> str:
        p = Path(path).resolve()
        return str(p.relative_to(self.root)) if p.is_relative_to(self.root) else path


async def _run(
    cmd: list[str], cwd: Path, timeout: float, env: dict[str, str] | None = None
) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(timeout):
            out, err = await proc.communicate()
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ReviewError(f"{cmd[0]} did not finish within {timeout:g}s") from None
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")
