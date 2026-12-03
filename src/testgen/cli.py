"""Command-line entry point. The agent loop is wired in at step 5."""

import argparse


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="testgen", description="Generate Go unit tests with an LLM agent.")
    parser.add_argument("target", help="path to the Go package to test")
    args = parser.parse_args(argv)
    print(f"testgen: target={args.target} (agent loop not implemented yet)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
