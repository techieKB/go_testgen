# testgen — Build Steps

The harness is written in **Python (3.12+)**. The target code, and the tests the agent generates, stay **Go**. The host or the sandbox image therefore needs a Go toolchain for `go test`, `go tool cover` and `gofmt`.

Tip: do step 2 (interface + mock) before the real API adapter. You can then build the loop test-first without paying for API calls.

---

## v0 — Bare loop + 4 tools

### 1. Setup
- **What:**
  - Create the Python project in place, pin the interpreter, and add dev tools.
  - Create this layout:
    ```
    go_test_writer/
    ├── pyproject.toml  .python-version  .gitignore  Makefile
    ├── src/testgen/
    │   ├── cli.py
    │   ├── llm/  tools/  agent/  review/  eval/
    │   └── prompts/
    ├── tests/                      # pytest for the harness
    └── targets/
        ├── toy/strutil/            # own go.mod, no _test.go
        └── corpus/<pkg>/           # own go.mod each (step 11)
    ```
  - Add one tiny toy **Go** package at `targets/toy/strutil`. Give it its own `go.mod` and no `_test.go` files. Include a few branches, at least one error return, and one edge case (empty input, unicode).
  - Every Go target gets its **own module**. Step 11 copies each package to a temp dir by itself, so it must build on its own.
  - `git init` with a `.gitignore` covering `.venv/`, `__pycache__/`, `*.out` and `coverage*`.
- **Why:** the `src/` layout sets clear package boundaries. One `targets/` root gives the CLI, the eval runner and the path guards a single place to point at. The toy package is a known-good target before the corpus exists.
- **Hint:**
  - `uv init --package --name testgen` (run in the repo root; `uv init --package testgen` would create a subfolder)
  - `uv python pin 3.13` and `requires-python = ">=3.12"`. 3.15 may lack prebuilt wheels for pydantic-core and tree-sitter.
  - `uv add --dev pytest pytest-asyncio ruff mypy`
  - `cd targets/toy/strutil && go mod init example.com/strutil`
  - Move the empty `eval/run.py` into `src/testgen/eval/`.
- **Lookup:** `uv` (or `pip` + `venv`), `pyproject.toml`, `ruff`, `pytest`.
- **Done:**
  - `uv run pytest` passes (one smoke test that imports `testgen`).
  - `uv run ruff check` is clean.
  - `cd targets/toy/strutil && go build ./... && go vet ./...` succeeds.
  - `go test ./...` in the toy package reports "no test files".

### 2. `llm.Client` protocol + mock
- **What:** define your own neutral types (`Message`, `ToolCall`, `Usage`, `Request`, `Response`) as dataclasses or pydantic models, plus a `Client` protocol with a single `complete` method. Build a scripted mock that returns preset replies in order and records the requests it receives.
- **Why:** this unlocks free unit tests, provider swaps, and replaying runs. Don't let SDK types leak into this module.
- **Hint:** `class Client(Protocol): async def complete(self, req: Request) -> Response: ...` · `@dataclass class MockClient: replies: list[Response]; calls: list[Request] = field(default_factory=list)`
- **Lookup:** `typing.Protocol`, `dataclasses`. Go async from the start: the eval runner (step 11) needs concurrency.

### 3. Anthropic adapter
- **What:** implement `Client` on top of the SDK by converting your types to and from SDK types.
- **Why:** keeps the SDK out of the agent loop.
- **Hint:** `anthropic.AsyncAnthropic().messages.create(...)`
- **Lookup:** `anthropic` Python SDK, the "tool use" docs, `tool_use` / `tool_result` blocks with matching `tool_use_id`, and the `stop_reason` values.

### 4. Tool registry + the 4 tools
- **What:** a tool protocol (name, description, JSON Schema, execute) and a registry keyed by name. Implement `list_files` (`Path.iterdir`), `read_file` (`Path.read_text`), `write_test_file` (`Path.write_text`) and `run_tests` (`go test -coverprofile` via `subprocess`).
- **Why:** the loop dispatches by name and stays unaware of individual tools. A coverage profile gives you a number you can parse.
- **Hint:** `async def execute(self, args: dict) -> str` · one pydantic input model per tool, `Model.model_json_schema()` for the schema · `asyncio.create_subprocess_exec("go", "test", "-coverprofile=c.out", "./...", cwd=root)`
- **Lookup:** pydantic `model_json_schema`, `go tool cover -func` (parse the `total:` line).

### 5. Agent loop + prompt + CLI
- **What:** implement the loop from the plan. Run every tool call in a reply, and send each tool error back as a `tool_result` with `is_error` set instead of crashing. Write a minimal system prompt with an explicit stop condition. Add a CLI entry that reads the API key from env.
- **Why:** this is the core. The model fixes its own bad calls when it sees the error, and without a stop condition it never finishes.
- **Hint:** `for i in range(max_iter): ...` · `os.environ["ANTHROPIC_API_KEY"]` · `[project.scripts] testgen = "testgen.cli:main"` · `argparse` or `typer`
- **Done:** passing Go tests generated for the toy package.

---

## v1 — Guards

### 6. Input + path guards
- **What:**
  - Strict validation of tool inputs (reject unknown fields and wrong types).
  - Path allowlist: resolve the path, which must stay under the target root.
  - Reads: `.go` files only, with a size cap.
  - Writes: `_test.go` files only, never overwrite source, and content must parse as Go.
  - Truncate long tool output, keeping the head and tail.
- **Why:** model input is untrusted. Never touch source files. One huge output can blow the context.
- **Hint:** `model_config = ConfigDict(extra="forbid", strict=True)` · `p = (root / rel).resolve(); p.is_relative_to(root.resolve())` · `p.name.endswith("_test.go")` · Python can't parse Go, so pipe content to `gofmt -e` on stdin and reject on a non-zero exit.
- **Lookup:** pydantic strict mode, `Path.resolve(strict=...)` and symlink behavior, `os.open(..., os.O_NOFOLLOW)`.

### 7. Docker sandbox + timeouts
- **What:** run `go test` in a container with no network, CPU/memory/pid limits, and a non-root user. Put deadlines on each tool call, each API call, and the whole run.
- **Why:** generated tests are untrusted code, and one hung test must not stall the run.
- **Hint:** `docker run --rm --network=none --memory=512m --cpus=1 ... golang:1.24 go test ...` · `async with asyncio.timeout(60):` · `AsyncAnthropic(timeout=...)`
- **Lookup:** Docker run flags (`--read-only`, `--pids-limit`). With no network the container can't download modules, so mount `GOMODCACHE` or use `go mod vendor`. Also `go test -timeout`. Kill the process on timeout (`proc.kill()`), and use `docker run --name` + `docker kill` so the container dies too.

### 8. Iteration + cost budget
- **What:** cap iterations. Sum the token usage from each response, multiply by per-model prices from config, and stop with a clear status when the budget is hit.
- **Why:** stops infinite fix loops and runaway spend.
- **Hint:** `resp.usage.input_tokens` · prices in a `prices.toml`, read with `tomllib` · a `RunStatus` enum (`DONE`, `MAX_ITER`, `BUDGET`, `TIMEOUT`, `ERROR`)
- **Lookup:** the Anthropic pricing page. Don't hard-code prices.
- **Done:** pytest unit tests (using the mock) prove that `../` paths, non-test writes, infinite loops, and budget overruns are all refused.

---

## v2 — Review + Learn

### 9. Production system prompt
- **What:** your Go test conventions (table-driven tests, `t.Run`, `t.Parallel`, black-box vs white-box testing, no external deps) plus 1–2 full example Go tests.
- **Why:** examples shape output more than rules do.
- **Hint:** keep the prompt in `src/testgen/prompts/system.md` and load it with `importlib.resources.files("testgen.prompts").joinpath("system.md").read_text()`.
- **Lookup:** the Go wiki "TableDrivenTests" page.

### 10. Two-stage reviewer
- **What:**
  - Stage 1 (static): walk the Go AST and flag `t.Skip`, tests with no `t.Error`/`t.Fatal`, and tests that only check `err == nil`.
  - Stage 2 (LLM): send the source and the test to the model and get back a structured verdict that catches copied outputs and trivial tests.
  - Feed rejections back to the agent, with a cap on review rounds.
- **Why:** the static stage is cheap and deterministic, and the LLM stage catches subtle problems. Sending feedback lets the agent fix its own weak tests.
- **Hint:** Python has no Go AST. Pick one:
  - `tree-sitter` + `tree-sitter-go`: stays pure Python; query `call_expression` nodes inside `func Test*`.
  - A ~50-line Go helper (`tools/goreview/main.go`) using `go/ast` that prints findings as JSON, called via `subprocess`. Exact Go semantics, at the cost of a second language in the repo.
  - Verdict shape: `{"verdict":"reject","issues":[...]}`, parsed into a pydantic model.
- **Lookup:** forcing JSON output with a single "report" tool and `tool_choice={"type": "tool", "name": "report"}`.
- **Done:** write about 6 hand-made weak Go test files plus 1 good one as pytest fixtures. The reviewer rejects all the weak ones and accepts the good one.

---

## v3 — Score

### 11. Corpus + eval runner + scorecard
- **What:**
  - Build 10–15 varied **Go** packages under `targets/corpus/`, each its own module (errors, methods, interfaces, generics, IO/time, concurrency) with no existing tests.
  - The runner copies each package to a temp dir, runs the agent with bounded concurrency, and collects per-run results: compiled, passed, coverage gain, cost, iterations.
  - Print a table, write JSON, and diff against a saved baseline.
  - Add `make eval`.
- **Why:** one package proves nothing. The baseline diff catches prompt regressions.
- **Hint:** `tempfile.TemporaryDirectory()` + `shutil.copytree` · `asyncio.Semaphore(n)` inside an `asyncio.TaskGroup` · `eval: ; uv run python -m testgen.eval`
- **Lookup:** `asyncio.TaskGroup`, `rich.table` (or `tabulate`), `json.dump` of dataclasses via `dataclasses.asdict`.

---

## Harness hardening

### 12. Retries, context trimming, caching
- **What:**
  - Wrap `Client` in a retry decorator: exponential backoff with jitter on 429 and 5xx, never retry 4xx.
  - When history gets too long, drop old test outputs and keep the system prompt, the first request, and the last N turns. Never split a `tool_use` from its `tool_result`.
  - Mark the system prompt and tool definitions as cacheable.
- **Why:** transient API errors are normal, long fix loops overflow the context, and the system prompt and tool definitions repeat every turn, so caching cuts cost.
- **Hint:** `class RetryClient: def __init__(self, inner: Client): ...` · catch `anthropic.RateLimitError`, `anthropic.InternalServerError`
- **Lookup:** `tenacity` (`wait_random_exponential`, `retry_if_exception_type`); check the SDK's built-in `max_retries` first. Also `client.messages.count_tokens` and `cache_control`.

---

## v4 — Ops

### 13. Logging + config
- **What:** a JSON logger carrying a `run_id`, with one line per model turn (tokens, stop reason, latency) and one per tool call (name, result, duration). Config comes from env, with CLI flags overriding and defaults in one settings class.
- **Why:** you can debug bad runs afterwards, and no secrets live in code.
- **Hint:** `structlog.get_logger().bind(run_id=str(uuid.uuid4()))` · `class Settings(BaseSettings): model: str = "claude-sonnet-5-5"` · `time.perf_counter()` for latency
- **Lookup:** `structlog` (or stdlib `logging` + `python-json-logger`), `pydantic-settings`. Default model `claude-sonnet-5-5`; the reviewer could use `claude-haiku-5-5`.

### 14. Tests for the harness
- **What:** parametrized pytest tests for every guard using `tmp_path`. Mock-driven tests for the loop: tool call, multiple calls in one reply, tool error, max iterations, budget, retries. Optionally record real API exchanges to JSON and replay them through the mock.
- **Why:** guards are security code, and replay gives realistic regression tests for free.
- **Hint:** `@pytest.mark.parametrize` · `pytest-asyncio` (`asyncio_mode = "auto"`) · mark tests that need Go or Docker with `@pytest.mark.skipif(shutil.which("go") is None, ...)`.

### 15. CI + README
- **What:** a GitHub Actions workflow running `ruff check`, `ruff format --check`, `mypy` (or `pyright`), `pytest`, and `make eval` (API key from secrets, with a cost cap). The README covers usage, config, guards, eval, and a sample scorecard.
- **Why:** the plan requires an eval on every PR.
- **Lookup:** `astral-sh/setup-uv` (or `actions/setup-python`), plus `actions/setup-go` because the targets are still Go. Fork PRs don't get secrets, so decide how to handle them.
