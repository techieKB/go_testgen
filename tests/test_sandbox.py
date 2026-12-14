import asyncio
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from testgen.tools.sandbox import OUT_DIR, DockerRunner, ExecResult, LocalRunner

PY = sys.executable


def wait_until_gone(pid: int, seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


# LocalRunner


async def test_local_runner_returns_exit_code_and_merged_output(tmp_path: Path) -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"

    result = await LocalRunner().run([PY, "-c", code], workdir=tmp_path, outdir=tmp_path, timeout=10)

    assert result.exit_code == 3
    assert "out" in result.output
    assert "err" in result.output
    assert result.timed_out is False


async def test_local_runner_runs_in_workdir(tmp_path: Path) -> None:
    result = await LocalRunner().run(
        [PY, "-c", "import os; print(os.getcwd())"], workdir=tmp_path, outdir=tmp_path, timeout=10
    )
    assert Path(result.output.strip()).resolve() == tmp_path.resolve()


async def test_local_runner_replaces_out_dir_token(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()

    result = await LocalRunner().run(
        [PY, "-c", "import sys; print(sys.argv[1])", f"{OUT_DIR}/cover.out"],
        workdir=tmp_path,
        outdir=out,
        timeout=10,
    )

    assert result.output.strip() == f"{out}/cover.out"


async def test_local_runner_kills_on_timeout(tmp_path: Path) -> None:
    start = time.monotonic()

    result = await LocalRunner().run(
        [PY, "-c", "import time; print('started', flush=True); time.sleep(30)"],
        workdir=tmp_path,
        outdir=tmp_path,
        timeout=0.5,
    )

    assert result.timed_out is True
    assert result.exit_code != 0
    assert "started" in result.output
    assert time.monotonic() - start < 5


async def test_local_runner_kills_child_processes_on_timeout(tmp_path: Path) -> None:
    pidfile = tmp_path / "child.pid"
    script = f"sleep 30 & echo $! > {pidfile}; wait"

    result = await LocalRunner().run(["sh", "-c", script], workdir=tmp_path, outdir=tmp_path, timeout=0.5)

    assert result.timed_out
    assert wait_until_gone(int(pidfile.read_text()))


async def test_local_runner_kills_process_when_cancelled(tmp_path: Path) -> None:
    pidfile = tmp_path / "child.pid"
    script = f"sleep 30 & echo $! > {pidfile}; wait"
    task = asyncio.create_task(
        LocalRunner().run(["sh", "-c", script], workdir=tmp_path, outdir=tmp_path, timeout=60)
    )
    for _ in range(100):
        if pidfile.exists() and pidfile.read_text().strip():
            break
        await asyncio.sleep(0.02)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert wait_until_gone(int(pidfile.read_text()))


async def test_local_runner_caps_captured_output(tmp_path: Path) -> None:
    code = "import sys; sys.stdout.write('a' * 50_000 + 'b' * 50_000)"

    result = await LocalRunner(max_capture_bytes=2_000).run(
        [PY, "-c", code], workdir=tmp_path, outdir=tmp_path, timeout=10
    )

    assert len(result.output) < 3_000
    assert result.output.startswith("aaa")
    assert result.output.endswith("bbb")
    assert "dropped" in result.output


# DockerRunner: the command it builds


def docker_args(tmp_path: Path) -> list[str]:
    runner = DockerRunner(image="golang:test", go_cache=tmp_path / "gocache", mod_cache=tmp_path / "mod")
    return runner.command(
        ["go", "test", f"-coverprofile={OUT_DIR}/cover.out", "./..."],
        workdir=tmp_path / "pkg",
        outdir=tmp_path / "out",
        name="testgen-abc",
    )


def test_docker_command_isolates_the_container(tmp_path: Path) -> None:
    args = docker_args(tmp_path)

    assert args[:3] == ["docker", "run", "--rm"]
    for flag in [
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--init",
    ]:
        assert flag in args
    assert any(a.startswith("--memory=") for a in args)
    assert any(a.startswith("--cpus=") for a in args)
    assert any(a.startswith("--pids-limit=") for a in args)
    assert args[args.index("--user") + 1] == f"{os.getuid()}:{os.getgid()}"
    assert args[args.index("--name") + 1] == "testgen-abc"


def test_docker_command_mounts_package_read_only_and_outdir_writable(tmp_path: Path) -> None:
    args = docker_args(tmp_path)
    mounts = [args[i + 1] for i, a in enumerate(args) if a == "-v"]

    assert f"{tmp_path / 'pkg'}:/work:ro" in mounts
    assert f"{tmp_path / 'out'}:/out" in mounts
    assert f"{tmp_path / 'gocache'}:/gocache" in mounts
    assert f"{tmp_path / 'mod'}:/gomodcache:ro" in mounts
    assert args[args.index("-w") + 1] == "/work"


def test_docker_command_disables_module_downloads(tmp_path: Path) -> None:
    args = docker_args(tmp_path)
    env = [args[i + 1] for i, a in enumerate(args) if a == "-e"]
    assert "GOPROXY=off" in env
    assert "GOCACHE=/gocache" in env
    assert "GOMODCACHE=/gomodcache" in env


def test_docker_command_ends_with_image_and_rewritten_command(tmp_path: Path) -> None:
    args = docker_args(tmp_path)
    assert args[-5:] == ["golang:test", "go", "test", "-coverprofile=/out/cover.out", "./..."]


# DockerRunner: real containers (skipped unless the daemon is up and the image is pulled)

IMAGE = DockerRunner().image


def docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=20)
    return probe.returncode == 0


needs_docker = pytest.mark.skipif(not docker_ready(), reason=f"needs a running Docker daemon and {IMAGE}")


@pytest.fixture
def docker_runner(tmp_path: Path) -> DockerRunner:
    return DockerRunner(go_cache=tmp_path / "gocache", mod_cache=None)


@needs_docker
async def test_docker_runs_go(tmp_path: Path, docker_runner: DockerRunner) -> None:
    result = await docker_runner.run(["go", "version"], workdir=tmp_path, outdir=tmp_path, timeout=120)
    assert result.exit_code == 0, result.output
    assert "go version" in result.output


@needs_docker
async def test_docker_has_no_network(tmp_path: Path, docker_runner: DockerRunner) -> None:
    script = "getent hosts proxy.golang.org || echo NO_DNS"
    result = await docker_runner.run(["sh", "-c", script], workdir=tmp_path, outdir=tmp_path, timeout=60)
    assert "NO_DNS" in result.output


@needs_docker
async def test_docker_cannot_write_package(tmp_path: Path, docker_runner: DockerRunner) -> None:
    (tmp_path / "src.go").write_text("package x\n")
    out = tmp_path / "out"
    out.mkdir()

    result = await docker_runner.run(
        ["sh", "-c", "echo hacked > /work/src.go; echo ok > /out/written"],
        workdir=tmp_path,
        outdir=out,
        timeout=60,
    )

    assert (tmp_path / "src.go").read_text() == "package x\n"
    assert (out / "written").read_text().strip() == "ok", result.output


@needs_docker
async def test_docker_timeout_kills_container(tmp_path: Path, docker_runner: DockerRunner) -> None:
    result = await docker_runner.run(["sleep", "60"], workdir=tmp_path, outdir=tmp_path, timeout=3)

    assert result.timed_out
    leftover = subprocess.run(
        ["docker", "ps", "-q", "--filter", "name=testgen-"], capture_output=True, text=True, timeout=20
    )
    assert leftover.stdout.strip() == ""


def test_exec_result_defaults() -> None:
    assert ExecResult(exit_code=0, output="").timed_out is False
