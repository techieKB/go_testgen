.PHONY: test lint eval

test:
	uv run pytest

lint:
	uv run ruff check
	uv run ruff format --check

eval:
	uv run python -m testgen.eval.run
