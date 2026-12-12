"""Command-line entry point: testgen <package dir>."""

import argparse
import asyncio
import sys
from pathlib import Path

from testgen.agent import Agent, RunResult, RunStatus
from testgen.llm import Client
from testgen.prompts import load_system_prompt
from testgen.tools import ToolRegistry, default_tools

DEFAULT_MODEL = "gemma4"


def build_task(root: Path, coverage: float) -> str:
    return (
        f"Write Go unit tests for the package in {root}.\n"
        f"Target statement coverage: {coverage:g}%.\n"
        "All tool paths are relative to the package root; use '.' for the root itself."
    )


def main(argv: list[str] | None = None, client: Client | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testgen", description="Generate Go unit tests with an LLM agent.")
    parser.add_argument("target", help="path to the Go package to test")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"model name (default: {DEFAULT_MODEL})")
    parser.add_argument("--max-iter", type=int, default=20, help="maximum model turns (default: 20)")
    parser.add_argument("--coverage", type=float, default=80.0, help="target coverage percent (default: 80)")
    parser.add_argument("--host", default=None, help="Ollama server URL (default: $OLLAMA_HOST or localhost)")
    args = parser.parse_args(argv)

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"testgen: {args.target} is not a directory", file=sys.stderr)
        return 2

    if client is None:
        # Imported here so tests and other providers never load the Ollama SDK.
        from testgen.llm.ollama_client import OllamaClient

        client = OllamaClient(host=args.host)

    agent = Agent(
        client=client,
        registry=ToolRegistry(default_tools(root)),
        model=args.model,
        system_prompt=load_system_prompt(),
        max_iter=args.max_iter,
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
