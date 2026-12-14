"""Where untrusted commands run: on this machine, or in a locked-down Docker container.

Generated tests are code the model wrote, so `go test` must never run with full access.
A runner runs one command with a deadline and always kills it, and everything it started, on timeout
or cancellation.
"""

import asyncio
import contextlib
import os
import signal
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# Stands for the writable output directory inside a command; each runner swaps in its own view of it.
OUT_DIR = "$OUT"
MAX_CAPTURE_BYTES = 1_000_000
DEFAULT_IMAGE = "golang:1.25"


@dataclass(frozen=True, slots=True)
class ExecResult:
    exit_code: int
    output: str
    timed_out: bool = False


class Runner(Protocol):
    async def run(self, cmd: list[str], *, workdir: Path, outdir: Path, timeout: float) -> ExecResult:
        """Run cmd in workdir. OUT_DIR in an argument refers to outdir, the only place it may write."""
        ...


class LocalRunner:
    """Runs commands directly on this machine. Kills the whole process group on timeout.

    It does not isolate anything: a generated test can read or write any file you can. Use it only
    for trusted packages or when Docker is unavailable.
    """

    def __init__(self, max_capture_bytes: int = MAX_CAPTURE_BYTES) -> None:
        self.max_capture_bytes = max_capture_bytes

    async def run(self, cmd: list[str], *, workdir: Path, outdir: Path, timeout: float) -> ExecResult:
        argv = [a.replace(OUT_DIR, str(outdir)) for a in cmd]
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=workdir,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            # Own process group, so killing it also kills the test binary `go test` starts.
            start_new_session=True,
        )

        async def kill() -> None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, signal.SIGKILL)

        return await _supervise(proc, timeout, self.max_capture_bytes, kill, always_kill=True)


class DockerRunner:
    """Runs commands in a throwaway container.

    The container has no network, limited CPU, memory and process count, no Linux capabilities,
    a read-only root filesystem, and runs as your user, not root. The package is mounted read-only,
    so generated tests cannot change its source; only outdir is writable.
    """

    def __init__(
        self,
        image: str = DEFAULT_IMAGE,
        *,
        go_cache: Path | None = None,
        mod_cache: Path | None = None,
        memory: str = "1g",
        cpus: str = "2",
        pids: int = 512,
        max_capture_bytes: int = MAX_CAPTURE_BYTES,
        docker: str = "docker",
    ) -> None:
        self.image = image
        # Kept between runs so the standard library is not recompiled every time.
        self.go_cache = go_cache or Path.home() / ".cache" / "testgen" / "gocache"
        self.mod_cache = mod_cache
        self.memory = memory
        self.cpus = cpus
        self.pids = pids
        self.max_capture_bytes = max_capture_bytes
        self.docker = docker

    def command(self, cmd: list[str], *, workdir: Path, outdir: Path, name: str) -> list[str]:
        """The full `docker run` argv for cmd. Pure, so it can be tested without Docker."""
        args = [
            self.docker, "run", "--rm",
            "--name", name,
            "--network=none",
            f"--memory={self.memory}",
            f"--memory-swap={self.memory}",
            f"--cpus={self.cpus}",
            f"--pids-limit={self.pids}",
            "--read-only",
            "--tmpfs", "/tmp:rw,exec,size=512m",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--init",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{workdir}:/work:ro",
            "-v", f"{outdir}:/out",
            "-v", f"{self.go_cache}:/gocache",
            "-w", "/work",
            "-e", "HOME=/tmp",
            "-e", "GOPATH=/tmp/go",
            "-e", "GOCACHE=/gocache",
            "-e", "GOPROXY=off",
            "-e", "GOTOOLCHAIN=local",
            "-e", "GOFLAGS=-buildvcs=false",
        ]  # fmt: skip
        if self.mod_cache is not None:
            args += ["-v", f"{self.mod_cache}:/gomodcache:ro", "-e", "GOMODCACHE=/gomodcache"]
        args.append(self.image)
        args += [a.replace(OUT_DIR, "/out") for a in cmd]
        return args

    async def run(self, cmd: list[str], *, workdir: Path, outdir: Path, timeout: float) -> ExecResult:
        self.go_cache.mkdir(parents=True, exist_ok=True)
        name = f"testgen-{uuid.uuid4().hex[:12]}"
        argv = self.command(cmd, workdir=workdir.resolve(), outdir=outdir.resolve(), name=name)
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )

        async def kill() -> None:
            # Killing the docker CLI does not stop the container; the daemon must be told.
            killer = await asyncio.create_subprocess_exec(
                self.docker, "kill", name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(15):
                    await killer.wait()

        return await _supervise(proc, timeout, self.max_capture_bytes, kill, always_kill=False)


async def _supervise(
    proc: asyncio.subprocess.Process,
    timeout: float,
    max_capture_bytes: int,
    kill: Callable[[], Awaitable[None]],
    *,
    always_kill: bool,
) -> ExecResult:
    """Collect proc's output until it exits or timeout passes; kill it if it is still running."""
    capture = _Capture(max_capture_bytes)
    timed_out = False
    try:
        async with asyncio.timeout(timeout):
            assert proc.stdout is not None
            while chunk := await proc.stdout.read(65536):
                capture.add(chunk)
            await proc.wait()
    except TimeoutError:
        timed_out = True
    finally:
        # Also runs on cancellation (e.g. the whole agent run timed out), so nothing is left behind.
        if always_kill or proc.returncode is None:
            await kill()
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
    exit_code = proc.returncode if proc.returncode is not None else -1
    return ExecResult(exit_code=exit_code, output=capture.text(), timed_out=timed_out)


class _Capture:
    """Keeps the first and last max_bytes/2 of a stream, so a test printing forever cannot eat memory."""

    def __init__(self, max_bytes: int) -> None:
        self.half = max_bytes // 2
        self.head = bytearray()
        self.tail = bytearray()
        self.dropped = 0

    def add(self, chunk: bytes) -> None:
        room = self.half - len(self.head)
        if room > 0:
            self.head += chunk[:room]
            chunk = chunk[room:]
        if chunk:
            self.tail += chunk
            excess = len(self.tail) - self.half
            if excess > 0:
                del self.tail[:excess]
                self.dropped += excess

    def text(self) -> str:
        head = self.head.decode(errors="replace")
        tail = self.tail.decode(errors="replace")
        if self.dropped:
            return f"{head}\n... [{self.dropped} bytes of output dropped] ...\n{tail}"
        return head + tail
