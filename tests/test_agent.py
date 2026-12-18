"""Behaviour of the agent loop. These fail until Agent.run in src/testgen/agent/loop.py is written."""

import asyncio
from typing import ClassVar

import pytest
from pydantic import BaseModel

from testgen.agent import Agent, RunStatus
from testgen.agent.budget import Budget, ModelPrice
from testgen.llm import (
    LLMError,
    MockClient,
    Request,
    Response,
    Role,
    StopReason,
    ToolCall,
    Usage,
)
from testgen.review import ReviewError, ReviewResult
from testgen.tools import Tool, ToolRegistry


class EchoInput(BaseModel):
    text: str


class EchoTool(Tool[EchoInput]):
    name: ClassVar[str] = "echo"
    description: ClassVar[str] = "Echo text back."
    input_model: ClassVar[type[EchoInput]] = EchoInput

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def execute(self, args: EchoInput) -> str:
        self.seen.append(args.text)
        return f"echo: {args.text}"


def text_reply(text: str, tokens: int = 1) -> Response:
    return Response(
        text=text, stop_reason=StopReason.END_TURN, usage=Usage(input_tokens=tokens, output_tokens=tokens)
    )


def tool_reply(*calls: ToolCall, text: str = "", tokens: int = 1) -> Response:
    return Response(
        text=text,
        tool_calls=list(calls),
        stop_reason=StopReason.TOOL_USE,
        usage=Usage(input_tokens=tokens, output_tokens=tokens),
    )


def make_agent(replies: list[Response], max_iter: int = 10) -> tuple[Agent, MockClient, EchoTool]:
    client = MockClient(replies=replies)
    echo = EchoTool()
    agent = Agent(
        client=client,
        registry=ToolRegistry([echo]),
        model="test-model",
        system_prompt="SYSTEM",
        max_iter=max_iter,
    )
    return agent, client, echo


async def test_text_reply_finishes_the_run() -> None:
    agent, client, _ = make_agent([text_reply("all tests pass")])

    result = await agent.run("write tests")

    assert result.status is RunStatus.DONE
    assert result.text == "all tests pass"
    assert result.iterations == 1
    assert len(client.calls) == 1


async def test_request_carries_model_system_prompt_task_and_tools() -> None:
    agent, client, _ = make_agent([text_reply("done")])

    await agent.run("write tests for strutil")

    req = client.calls[0]
    assert req.model == "test-model"
    assert req.system == "SYSTEM"
    assert [s.name for s in req.tools] == ["echo"]
    assert len(req.messages) == 1
    assert req.messages[0].role is Role.USER
    assert req.messages[0].text == "write tests for strutil"


async def test_tool_call_is_run_and_result_sent_back() -> None:
    call = ToolCall(id="c1", name="echo", args={"text": "hi"})
    agent, client, echo = make_agent([tool_reply(call, text="let me echo"), text_reply("done")])

    result = await agent.run("task")

    assert echo.seen == ["hi"]
    assert result.status is RunStatus.DONE
    assert result.iterations == 2

    history = client.calls[1].messages
    assert [m.role for m in history] == [Role.USER, Role.ASSISTANT, Role.USER]
    assert history[1].text == "let me echo"
    assert history[1].tool_calls == [call]
    [tool_result] = history[2].tool_results
    assert tool_result.tool_call_id == "c1"
    assert tool_result.content == "echo: hi"
    assert tool_result.is_error is False


async def test_all_calls_in_one_reply_are_answered_in_one_turn_in_order() -> None:
    calls = [ToolCall(id=f"c{i}", name="echo", args={"text": str(i)}) for i in range(3)]
    agent, client, echo = make_agent([tool_reply(*calls), text_reply("done")])

    await agent.run("task")

    assert echo.seen == ["0", "1", "2"]
    history = client.calls[1].messages
    assert len(history) == 3
    assert [r.tool_call_id for r in history[2].tool_results] == ["c0", "c1", "c2"]


async def test_tool_error_is_sent_back_and_run_continues() -> None:
    bad = ToolCall(id="c1", name="no_such_tool", args={})
    agent, client, _ = make_agent([tool_reply(bad), text_reply("recovered")])

    result = await agent.run("task")

    assert result.status is RunStatus.DONE
    assert result.text == "recovered"
    [tool_result] = client.calls[1].messages[2].tool_results
    assert tool_result.is_error is True


async def test_stops_at_max_iterations() -> None:
    replies = [tool_reply(ToolCall(id=f"c{i}", name="echo", args={"text": "x"})) for i in range(10)]
    agent, client, _ = make_agent(replies, max_iter=3)

    result = await agent.run("task")

    assert result.status is RunStatus.MAX_ITER
    assert result.iterations == 3
    assert len(client.calls) == 3


async def test_usage_is_summed_across_turns() -> None:
    call = ToolCall(id="c1", name="echo", args={"text": "x"})
    agent, _, _ = make_agent([tool_reply(call, tokens=10), text_reply("done", tokens=5)])

    result = await agent.run("task")

    assert result.usage == Usage(input_tokens=15, output_tokens=15)


async def test_result_keeps_full_history() -> None:
    call = ToolCall(id="c1", name="echo", args={"text": "x"})
    agent, _, _ = make_agent([tool_reply(call), text_reply("done")])

    result = await agent.run("task")

    assert [m.role for m in result.messages] == [Role.USER, Role.ASSISTANT, Role.USER, Role.ASSISTANT]
    assert result.messages[-1].text == "done"


class HangingClient:
    """Answers the first call with a tool call, then never answers again."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, req: Request) -> Response:
        self.calls += 1
        if self.calls == 1:
            return tool_reply(ToolCall(id="c1", name="echo", args={"text": "x"}), tokens=4)
        await asyncio.sleep(30)
        raise AssertionError("unreachable")


async def test_run_timeout_stops_run_and_keeps_history() -> None:
    agent = Agent(
        client=HangingClient(),
        registry=ToolRegistry([EchoTool()]),
        model="m",
        system_prompt="S",
        run_timeout=0.3,
    )

    result = await agent.run("task")

    assert result.status is RunStatus.TIMEOUT
    assert result.iterations == 1
    assert result.usage == Usage(input_tokens=4, output_tokens=4)
    assert [m.role for m in result.messages] == [Role.USER, Role.ASSISTANT, Role.USER]


def budget_agent(
    replies: list[Response], budget: Budget, max_iter: int = 10
) -> tuple[Agent, MockClient, EchoTool]:
    client = MockClient(replies=replies)
    echo = EchoTool()
    agent = Agent(
        client=client,
        registry=ToolRegistry([echo]),
        model="m",
        system_prompt="S",
        max_iter=max_iter,
        budget=budget,
    )
    return agent, client, echo


def echo_calls(n: int, tokens: int) -> list[Response]:
    return [
        tool_reply(ToolCall(id=f"c{i}", name="echo", args={"text": str(i)}), tokens=tokens) for i in range(n)
    ]


async def test_token_budget_stops_run_without_running_last_tools() -> None:
    # Each reply uses 20 tokens; the third pushes the total to 60, over the 50 limit.
    agent, client, echo = budget_agent(echo_calls(10, tokens=10), Budget(max_tokens=50))

    result = await agent.run("task")

    assert result.status is RunStatus.BUDGET
    assert len(client.calls) == 3
    assert echo.seen == ["0", "1"]
    assert result.usage == Usage(input_tokens=30, output_tokens=30)
    assert "token" in result.detail
    assert result.messages[-1].role is Role.ASSISTANT


async def test_cost_budget_stops_run_and_reports_cost() -> None:
    price = ModelPrice(input_per_mtok=1_000_000, output_per_mtok=1_000_000)  # $1 per token
    agent, client, _ = budget_agent(echo_calls(10, tokens=1), Budget(max_cost_usd=5.0, price=price))

    result = await agent.run("task")

    assert result.status is RunStatus.BUDGET
    assert len(client.calls) == 3
    assert result.cost_usd == pytest.approx(6.0)
    assert "$" in result.detail


async def test_cost_is_reported_on_normal_finish() -> None:
    agent, _, _ = budget_agent([text_reply("done", tokens=5)], Budget(price=ModelPrice(1_000_000, 1_000_000)))

    result = await agent.run("task")

    assert result.status is RunStatus.DONE
    assert result.cost_usd == pytest.approx(10.0)


async def test_cost_is_none_without_price() -> None:
    agent, _, _ = make_agent([text_reply("done")])
    result = await agent.run("task")
    assert result.cost_usd is None


class FailingClient:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, req: Request) -> Response:
        self.calls += 1
        if self.calls == 1:
            return tool_reply(ToolCall(id="c1", name="echo", args={"text": "x"}), tokens=2)
        raise LLMError("ollama: model not found", retryable=False, status_code=404)


async def test_llm_error_ends_run_with_error_status_and_history() -> None:
    agent = Agent(client=FailingClient(), registry=ToolRegistry([EchoTool()]), model="m", system_prompt="S")

    result = await agent.run("task")

    assert result.status is RunStatus.ERROR
    assert "model not found" in result.detail
    assert result.iterations == 1
    assert [m.role for m in result.messages] == [Role.USER, Role.ASSISTANT, Role.USER]


async def test_final_reply_over_budget_still_counts_as_done() -> None:
    agent, _, _ = budget_agent([text_reply("all done", tokens=100)], Budget(max_tokens=50))

    result = await agent.run("task")

    assert result.status is RunStatus.DONE


class ScriptedReviewer:
    def __init__(self, *results: ReviewResult | Exception) -> None:
        self.results = list(results)
        self.calls = 0

    async def review(self) -> ReviewResult:
        self.calls += 1
        outcome = self.results.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def review_agent(
    replies: list[Response], reviewer: ScriptedReviewer, rounds: int = 2, budget: Budget | None = None
) -> tuple[Agent, MockClient]:
    client = MockClient(replies=replies)
    agent = Agent(
        client=client,
        registry=ToolRegistry([EchoTool()]),
        model="m",
        system_prompt="S",
        reviewer=reviewer,
        max_review_rounds=rounds,
        budget=budget,
    )
    return agent, client


REJECTED = ReviewResult(accepted=False, stage="static", feedback="- x_test.go:6 TestReverse: calls t.Skip")


async def test_accepted_review_finishes_run() -> None:
    reviewer = ScriptedReviewer(ReviewResult(accepted=True, usage=Usage(3, 2)))
    agent, _ = review_agent([text_reply("done", tokens=1)], reviewer)

    result = await agent.run("task")

    assert result.status is RunStatus.DONE
    assert reviewer.calls == 1
    assert result.usage == Usage(input_tokens=4, output_tokens=3)


async def test_rejection_is_sent_back_and_agent_tries_again() -> None:
    reviewer = ScriptedReviewer(REJECTED, ReviewResult(accepted=True))
    agent, client = review_agent([text_reply("done"), text_reply("fixed")], reviewer)

    result = await agent.run("task")

    assert result.status is RunStatus.DONE
    assert result.text == "fixed"
    assert result.iterations == 2
    feedback = client.calls[1].messages[-1]
    assert feedback.role is Role.USER
    assert "rejected" in feedback.text
    assert "calls t.Skip" in feedback.text


async def test_run_ends_rejected_after_last_round() -> None:
    reviewer = ScriptedReviewer(REJECTED, REJECTED, REJECTED)
    agent, client = review_agent([text_reply("a"), text_reply("b"), text_reply("c")], reviewer, rounds=2)

    result = await agent.run("task")

    assert result.status is RunStatus.REJECTED
    assert reviewer.calls == 3
    assert len(client.calls) == 3
    assert "calls t.Skip" in result.detail


async def test_review_note_is_reported() -> None:
    reviewer = ScriptedReviewer(ReviewResult(accepted=True, note="model review skipped"))
    agent, _ = review_agent([text_reply("done")], reviewer)

    result = await agent.run("task")

    assert result.detail == "model review skipped"


async def test_review_error_ends_run_with_error() -> None:
    agent, _ = review_agent([text_reply("done")], ScriptedReviewer(ReviewError("no Go toolchain")))

    result = await agent.run("task")

    assert result.status is RunStatus.ERROR
    assert "no Go toolchain" in result.detail


async def test_review_usage_counts_against_budget() -> None:
    reviewer = ScriptedReviewer(
        ReviewResult(accepted=False, feedback="- bad", usage=Usage(100, 100)), ReviewResult(accepted=True)
    )
    agent, client = review_agent(
        [text_reply("done"), text_reply("x")], reviewer, budget=Budget(max_tokens=50)
    )

    result = await agent.run("task")

    assert result.status is RunStatus.BUDGET
    assert len(client.calls) == 1
