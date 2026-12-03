# testgen: A Production-Grade AI Agent That Writes Go Unit Tests

## Overview

`testgen ./pkg/parser` reads the package, writes `parser_test.go`, runs `go test`, reads the failures, fixes the tests, and stops once they pass and coverage reaches the target.

**Why this project**

- **Small:** 4 tools and 1 loop
- **Verifiable:** tests either pass or fail, so you don't have to judge whether the output is "good"
- **Useful:** you'll actually use it on your own code
- **Covers everything:** the agent loop, the harness, and all four production steps (Learn, Guard, Review, Score)

## How It Works

```
messages = [system_prompt, user_request]
repeat (max N iterations):
    reply = llm(messages, tools)
    if reply asks to use a tool:
        result = run_tool(reply.tool, reply.args)
        add reply + result to messages
    else:
        return reply.text            # done
```

The model only *asks* for tool calls. The harness (your Python code) validates and executes them.

## Tools

| Tool | Does | Guard |
|---|---|---|
| `list_files(dir)` | Lists package files | Only inside the target dir |
| `read_file(path)` | Reads source | Only `.go` files, size cap |
| `write_test_file(path, content)` | Writes tests | **Only `*_test.go`**, never touches source |
| `run_tests(pkg)` | Runs `go test -cover` | Sandbox, timeout |

## Production-Grade Standards

| Area | Standard |
|---|---|
| **Learn** | System prompt with your testing conventions (table-driven tests, `t.Run` subtests) plus 1–2 example tests |
| **Guard** | Docker sandbox with no network and CPU/memory/time limits, path allowlist, max iterations, **token/cost budget per run** |
| **Review** | A second LLM pass rejects weak tests: no assertions, `t.Skip`, tests that only check `err == nil`, hard-coded outputs copied from the implementation |
| **Score** | An eval set of 10–15 small Go packages (a `targets/corpus/` set you control, one Go module each). Track **compile rate, pass rate, coverage gain, cost per run, iterations used** |
| **Harness** | Typed tool schemas with input validation, retries with backoff on API errors, context trimming when histories get long |
| **Observability** | Structured JSON logs (`structlog`) with a run ID, one log line per tool call and model turn |
| **Testing the harness** | **Mock LLM client** so you can unit-test the loop without paying for API calls |
| **Ops** | Config from env vars, API key never in code, CLI flags, CI runs the eval suite on every PR |

## Milestones

| Version | Goal | Done when |
|---|---|---|
| **v0** | Bare loop + 4 tools | Generates passing tests for one simple package |
| **v1** | Guards | Can't write outside `*_test.go`, can't loop forever, can't exceed budget |
| **v2** | Review | Reviewer catches deliberately weak tests you feed it |
| **v3** | Score | `make eval` prints a scorecard across the corpus |
| **v4** | Ops | CI, structured logs, mock-LLM unit tests, README |

## Suggested Layout

The harness is Python (3.12+); targets and generated tests are Go.

```
go_test_writer/
├── pyproject.toml          # uv project, dev deps, `testgen` script
├── Makefile                # `make eval`
├── src/testgen/
│   ├── cli.py              # CLI entry
│   ├── agent/              # loop + harness
│   ├── tools/              # 4 tools + validation
│   ├── llm/                # client protocol + mock
│   ├── review/             # reviewer pass
│   ├── eval/               # scorecard runner
│   └── prompts/            # system prompt .md
├── tests/                  # pytest for the harness
└── targets/
    ├── toy/strutil/        # first target, own go.mod
    └── corpus/<pkg>/       # eval corpus, own go.mod each
```

## Key Design Choice

Define `llm.Client` as a **`typing.Protocol`** from day one. That one decision:

- makes the agent loop unit-testable with a mock client,
- lets you swap model providers without touching the loop, and
- lets the eval harness replay runs.

## Alternative: Blockchain Transaction Explainer

If you'd rather stay in blockchain, build a **transaction explainer agent** instead. It takes a tx hash, fetches the receipt and logs over RPC, decodes them, and explains what happened in plain English.

- **Read-only**, so it's safer than an agent that writes files
- **Deterministic review:** every number in the explanation must match the RPC data
