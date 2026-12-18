import os
from typing import Any, cast

import httpx
import ollama
import pytest

from testgen.llm import (
    Client,
    LLMError,
    Message,
    Request,
    Role,
    StopReason,
    ToolCall,
    ToolResult,
    ToolSpec,
)
from testgen.llm.ollama_client import OllamaClient

READ_FILE = ToolSpec(
    name="read_file",
    description="Read a Go source file",
    input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
)


class FakeSDK:
    """Stands in for ollama.AsyncClient: records kwargs, returns or raises a scripted outcome."""

    def __init__(self, outcome: ollama.ChatResponse | Exception) -> None:
        self.outcome = outcome
        self.kwargs: dict[str, Any] = {}

    async def chat(self, **kwargs: Any) -> ollama.ChatResponse:
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def chat_response(
    content: str = "",
    tool_calls: list[tuple[str, dict[str, Any]]] | None = None,
    done_reason: str = "stop",
    prompt_eval_count: int | None = 12,
    eval_count: int | None = 7,
) -> ollama.ChatResponse:
    calls = [
        ollama.Message.ToolCall(function=ollama.Message.ToolCall.Function(name=n, arguments=a))
        for n, a in (tool_calls or [])
    ]
    return ollama.ChatResponse(
        model="m",
        message=ollama.Message(role="assistant", content=content, tool_calls=calls or None),
        done=True,
        done_reason=done_reason,
        prompt_eval_count=prompt_eval_count,
        eval_count=eval_count,
    )


def make_client(outcome: ollama.ChatResponse | Exception) -> tuple[OllamaClient, FakeSDK]:
    fake = FakeSDK(outcome)
    return OllamaClient(sdk=cast(ollama.AsyncClient, fake)), fake


def request(messages: list[Message], tools: list[ToolSpec] | None = None) -> Request:
    return Request(model="qwen3", system="You write Go tests.", messages=messages, tools=tools or [])


def test_satisfies_client_protocol() -> None:
    client, _ = make_client(chat_response())
    assert isinstance(client, Client)


async def test_sends_model_system_prompt_and_max_tokens() -> None:
    client, fake = make_client(chat_response("ok"))
    req = Request(model="qwen3", system="SYS", messages=[Message(role=Role.USER, text="hi")], max_tokens=99)

    await client.complete(req)

    assert fake.kwargs["model"] == "qwen3"
    assert fake.kwargs["messages"][0] == {"role": "system", "content": "SYS"}
    assert fake.kwargs["messages"][1] == {"role": "user", "content": "hi"}
    assert fake.kwargs["options"] == {"num_predict": 99}
    assert fake.kwargs["stream"] is False


async def test_passes_response_format_as_json_schema() -> None:
    client, fake = make_client(chat_response('{"ok": true}'))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    req = Request(
        model="m", system="s", messages=[Message(role=Role.USER, text="hi")], response_format=schema
    )

    await client.complete(req)

    assert fake.kwargs["format"] == schema


async def test_no_response_format_by_default() -> None:
    client, fake = make_client(chat_response("ok"))
    await client.complete(request([Message(role=Role.USER, text="hi")]))
    assert fake.kwargs["format"] is None


async def test_converts_tool_specs() -> None:
    client, fake = make_client(chat_response("ok"))

    await client.complete(request([Message(role=Role.USER, text="hi")], tools=[READ_FILE]))

    assert fake.kwargs["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a Go source file",
                "parameters": READ_FILE.input_schema,
            },
        }
    ]


async def test_omits_tools_when_none() -> None:
    client, fake = make_client(chat_response("ok"))
    await client.complete(request([Message(role=Role.USER, text="hi")]))
    assert fake.kwargs["tools"] is None


async def test_text_reply() -> None:
    client, _ = make_client(chat_response("all done", prompt_eval_count=40, eval_count=9))

    resp = await client.complete(request([Message(role=Role.USER, text="hi")]))

    assert resp.text == "all done"
    assert resp.tool_calls == []
    assert resp.stop_reason is StopReason.END_TURN
    assert (resp.usage.input_tokens, resp.usage.output_tokens) == (40, 9)


async def test_tool_call_reply_gets_unique_ids_and_tool_use_stop() -> None:
    reply = chat_response(tool_calls=[("read_file", {"path": "a.go"}), ("read_file", {"path": "b.go"})])
    client, _ = make_client(reply)

    resp = await client.complete(request([Message(role=Role.USER, text="hi")], tools=[READ_FILE]))

    assert resp.stop_reason is StopReason.TOOL_USE
    assert [(c.name, c.args) for c in resp.tool_calls] == [
        ("read_file", {"path": "a.go"}),
        ("read_file", {"path": "b.go"}),
    ]
    ids = [c.id for c in resp.tool_calls]
    assert all(ids) and len(set(ids)) == 2


@pytest.mark.parametrize(
    ("done_reason", "expected"),
    [("stop", StopReason.END_TURN), ("length", StopReason.MAX_TOKENS), ("load", StopReason.OTHER)],
)
async def test_stop_reason_mapping(done_reason: str, expected: StopReason) -> None:
    client, _ = make_client(chat_response("x", done_reason=done_reason))
    resp = await client.complete(request([Message(role=Role.USER, text="hi")]))
    assert resp.stop_reason is expected


async def test_missing_token_counts_become_zero() -> None:
    client, _ = make_client(chat_response("x", prompt_eval_count=None, eval_count=None))
    resp = await client.complete(request([Message(role=Role.USER, text="hi")]))
    assert (resp.usage.input_tokens, resp.usage.output_tokens) == (0, 0)


async def test_history_with_tool_calls_and_results() -> None:
    call = ToolCall(id="call_1", name="read_file", args={"path": "a.go"})
    history = [
        Message(role=Role.USER, text="write tests"),
        Message(role=Role.ASSISTANT, text="reading", tool_calls=[call]),
        Message(
            role=Role.USER,
            tool_results=[ToolResult(tool_call_id="call_1", content="package a")],
            text="also check b.go",
        ),
    ]
    client, fake = make_client(chat_response("ok"))

    await client.complete(request(history, tools=[READ_FILE]))

    assert fake.kwargs["messages"][1:] == [
        {"role": "user", "content": "write tests"},
        {
            "role": "assistant",
            "content": "reading",
            "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "a.go"}}}],
        },
        {"role": "tool", "tool_name": "read_file", "content": "package a"},
        {"role": "user", "content": "also check b.go"},
    ]


async def test_error_result_is_marked_in_content() -> None:
    call = ToolCall(id="call_1", name="read_file", args={"path": "../x"})
    history = [
        Message(role=Role.ASSISTANT, tool_calls=[call]),
        Message(
            role=Role.USER,
            tool_results=[ToolResult(tool_call_id="call_1", content="path escapes root", is_error=True)],
        ),
    ]
    client, fake = make_client(chat_response("ok"))

    await client.complete(request(history))

    assert fake.kwargs["messages"][-1] == {
        "role": "tool",
        "tool_name": "read_file",
        "content": "ERROR: path escapes root",
    }


async def test_result_for_unknown_call_id_is_rejected() -> None:
    history = [Message(role=Role.USER, tool_results=[ToolResult(tool_call_id="nope", content="x")])]
    client, _ = make_client(chat_response("ok"))

    with pytest.raises(ValueError, match="nope"):
        await client.complete(request(history))


@pytest.mark.parametrize(
    ("error", "retryable"),
    [
        (ollama.ResponseError("busy", status_code=503), True),
        (ollama.ResponseError("slow down", status_code=429), True),
        (ollama.ResponseError("model not found", status_code=404), False),
        (ConnectionError("refused"), True),
        (httpx.ReadTimeout("slow"), True),
    ],
)
async def test_sdk_errors_become_llm_errors(error: Exception, retryable: bool) -> None:
    client, _ = make_client(error)

    with pytest.raises(LLMError) as info:
        await client.complete(request([Message(role=Role.USER, text="hi")]))

    assert info.value.retryable is retryable
    assert info.value.__cause__ is error


LIVE_MODEL = os.environ.get("TESTGEN_OLLAMA_MODEL")


@pytest.mark.skipif(not LIVE_MODEL, reason="set TESTGEN_OLLAMA_MODEL and run `ollama serve` to enable")
async def test_live_tool_call() -> None:
    client = OllamaClient()
    req = Request(
        model=cast(str, LIVE_MODEL),
        system="Use the read_file tool to answer.",
        messages=[Message(role=Role.USER, text="Read the file strutil.go.")],
        tools=[READ_FILE],
    )

    resp = await client.complete(req)

    assert resp.stop_reason is StopReason.TOOL_USE
    assert resp.tool_calls[0].name == "read_file"
