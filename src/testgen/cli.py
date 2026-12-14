"""Command-line entry point: testgen <package dir>."""

import argparse
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

from testgen.agent import Agent, RunResult, RunStatus
from testgen.llm import Client
from testgen.prompts import load_system_prompt
from testgen.tools import DockerRunner, LocalRunner, Runner, ToolRegistry, default_tools
from testgen.tools.sandbox import DEFAULT_IMAGE

DEFAULT_MODEL = "gemma4"


def build_task(root: Path, coverage: float) -> str:
    return (
        f"Write Go unit tests for the package in {root}.\n"
        f"Target statement coverage: {coverage:g}%.\n"
        "All tool paths are relative to the package root; use '.' for the root itself."
    )


def docker_problem(image: str) -> str | None:
    """Why the Docker sandbox cannot run right now, or None if it can."""
    if shutil.which("docker") is None:
        return "docker is not installed"
    try:
        if subprocess.run(["docker", "info"], capture_output=True, timeout=20).returncode != 0:
            return "the Docker daemon is not running; start Docker Desktop"
        if subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=20).returncode:
            return f"image {image} is not available; run: docker pull {image}"
    except subprocess.TimeoutExpired:
        return "docker did not respond"
    return None


def host_mod_cache() -> Path | None:
    """The host's Go module cache, shared read-only with the container so packages with deps build."""
    if shutil.which("go") is None:
        return None
    out = subprocess.run(
        ["go", "env", "GOMODCACHE"], capture_output=True, text=True, timeout=20
    ).stdout.strip()
    return Path(out) if out and Path(out).is_dir() else None


def main(argv: list[str] | None = None, client: Client | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testgen", description="Generate Go unit tests with an LLM agent.")
    parser.add_argument("target", help="path to the Go package to test")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"model name (default: {DEFAULT_MODEL})")
    parser.add_argument("--max-iter", type=int, default=20, help="maximum model turns (default: 20)")
    parser.add_argument("--coverage", type=float, default=80.0, help="target coverage percent (default: 80)")
    parser.add_argument("--host", default=None, help="Ollama server URL (default: $OLLAMA_HOST or localhost)")
    parser.add_argument(
        "--sandbox",
        choices=["docker", "local"],
        default="docker",
        help="where go test runs: docker (isolated, default) or local (no isolation)",
    )
    parser.add_argument("--image", default=DEFAULT_IMAGE, help=f"Docker image (default: {DEFAULT_IMAGE})")
    parser.add_argument(
        "--test-timeout", type=float, default=120, help="seconds per go test run (default: 120)"
    )
    parser.add_argument(
        "--llm-timeout", type=float, default=300, help="seconds per model call (default: 300)"
    )
    parser.add_argument(
        "--run-timeout", type=float, default=1800, help="seconds for the whole run (default: 1800)"
    )
    args = parser.parse_args(argv)

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"testgen: {args.target} is not a directory", file=sys.stderr)
        return 2

    runner: Runner
    if args.sandbox == "docker":
        problem = docker_problem(args.image)
        if problem:
            print(f"testgen: {problem} (or pass --sandbox local to run without isolation)", file=sys.stderr)
            return 2
        runner = DockerRunner(args.image, mod_cache=host_mod_cache())
    else:
        print("testgen: warning: --sandbox local runs generated tests without isolation", file=sys.stderr)
        runner = LocalRunner()

    if client is None:
        # Imported here so tests and other providers never load the Ollama SDK.
        from testgen.llm.ollama_client import OllamaClient

        client = OllamaClient(host=args.host, timeout=args.llm_timeout)

    tools = default_tools(root, runner=runner, test_timeout=args.test_timeout)
    agent = Agent(
        client=client,
        # Backstop for every tool; run_tests enforces its own, shorter limit and kills the process.
        registry=ToolRegistry(tools, timeout=args.test_timeout + 30),
        model=args.model,
        system_prompt=load_system_prompt(),
        max_iter=args.max_iter,
        run_timeout=args.run_timeout,
    )
    result = asyncio.run(agent.run(build_task(root, args.coverage)))
    _report(result)
    return 0 if result.status is RunStatus.DONE else 1


def _report(result: RunResult) -> None:
    print(result.text)
    print()
    print(f"status: {result.status}")
    print(f"iterations: {result.iterations}")
    print(f"tokens: {result.usage.input_tokens} in, {result.usage.output_tokens} out")


if __name__ == "__main__":
    raise SystemExit(main())
