import dataclasses

import pytest

from testgen.llm import (
    Client,
    Message,
    MockClient,
    MockExhaustedError,
    Request,
    Response,
    Role,
    StopReason,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
)


def make_request(text: str = "hi") -> Request:
    return Request(
        model="test-model",
        system="you write tests",
        messages=[Message(role=Role.USER, text=text)],
        tools=[ToolSpec(name="read_file", description="reads a file", input_schema={"type": "object"})],
    )


def text_reply(text: str) -> Response:
    return Response(text=text, stop_reason=StopReason.END_TURN, usage=Usage(input_tokens=10, output_tokens=5))


def test_mock_satisfies_client_protocol() -> None:
    client: Client = MockClient(replies=[])
    assert isinstance(client, Client)


async def test_mock_returns_replies_in_order() -> None:
    first, second = text_reply("one"), text_reply("two")
    client = MockClient(replies=[first, second])

    assert await client.complete(make_request()) is first
    assert await client.complete(make_request()) is second


async def test_mock_records_requests() -> None:
    client = MockClient(replies=[text_reply("a"), text_reply("b")])
    r1, r2 = make_request("first"), make_request("second")

    await client.complete(r1)
    await client.complete(r2)

    assert client.calls == [r1, r2]


async def test_mock_raises_when_out_of_replies() -> None:
    client = MockClient(replies=[text_reply("only")])
    await client.complete(make_request())

    with pytest.raises(MockExhaustedError):
        await client.complete(make_request())


async def test_mock_does_not_mutate_callers_reply_list() -> None:
    replies = [text_reply("a")]
    client = MockClient(replies=replies)
    await client.complete(make_request())

    assert len(replies) == 1


def test_message_defaults_are_independent() -> None:
    a = Message(role=Role.ASSISTANT)
    b = Message(role=Role.ASSISTANT)
    assert a.tool_calls is not b.tool_calls
    assert a.tool_results is not b.tool_results


def test_tool_use_round_trip_shapes() -> None:
    call = ToolCall(id="call_1", name="read_file", args={"path": "strutil.go"})
    reply = Response(
        tool_calls=[call],
        stop_reason=StopReason.TOOL_USE,
        usage=Usage(input_tokens=1, output_tokens=1),
    )
    result = ToolResult(tool_call_id=call.id, content="package strutil", is_error=False)
    history = [
        Message(role=Role.ASSISTANT, text=reply.text, tool_calls=reply.tool_calls),
        Message(role=Role.USER, tool_results=[result]),
    ]

    assert history[1].tool_results[0].tool_call_id == history[0].tool_calls[0].id


def test_types_are_immutable() -> None:
    usage = Usage(input_tokens=1, output_tokens=2)
    with pytest.raises(dataclasses.FrozenInstanceError):
        usage.input_tokens = 5  # type: ignore[misc]


def test_usage_adds() -> None:
    total = Usage(input_tokens=1, output_tokens=2) + Usage(input_tokens=3, output_tokens=4)
    assert total == Usage(input_tokens=4, output_tokens=6)
