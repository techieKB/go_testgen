import asyncio
from dataclasses import dataclass, field

from testgen.agent.budget import Budget
from testgen.agent.result import RunResult, RunStatus
from testgen.llm import Client, LLMError, Message, Request, Role, Usage
from testgen.tools import ToolRegistry


@dataclass
class _Progress:
    """What the run has done so far; kept outside the loop so a timeout can still report it."""

    messages: list[Message]
    usage: Usage = field(default_factory=lambda: Usage(input_tokens=0, output_tokens=0))
    text: str = ""
    iterations: int = 0
    detail: str = ""
    cost_usd: float | None = None

    def result(self, status: RunStatus) -> RunResult:
        return RunResult(
            status=status,
            text=self.text,
            iterations=self.iterations,
            usage=self.usage,
            messages=self.messages,
            detail=self.detail,
            cost_usd=self.cost_usd,
        )


class Agent:
    """Runs the model-tool loop until the model stops calling tools, max_iter is reached,
    run_timeout seconds pass, the budget runs out, or the model call fails."""

    def __init__(
        self,
        client: Client,
        registry: ToolRegistry,
        model: str,
        system_prompt: str,
        max_iter: int = 20,
        max_tokens: int = 4096,
        run_timeout: float | None = None,
        budget: Budget | None = None,
    ) -> None:
        self.client = client
        self.registry = registry
        self.model = model
        self.system_prompt = system_prompt
        self.max_iter = max_iter
        self.max_tokens = max_tokens
        self.run_timeout = run_timeout
        self.budget = budget or Budget()

    async def run(self, task: str) -> RunResult:
        progress = _Progress(messages=[Message(role=Role.USER, text=task)])
        deadline = asyncio.timeout(self.run_timeout)
        try:
            async with deadline:
                return await self._loop(progress)
        except TimeoutError:
            # Only our own deadline means TIMEOUT; any other TimeoutError is a bug and should surface.
            if deadline.expired():
                return progress.result(RunStatus.TIMEOUT)
            raise

    async def _loop(self, progress: _Progress) -> RunResult:
        messages = progress.messages
        for iteration in range(1, self.max_iter + 1):
            try:
                response = await self.client.complete(self._request(messages))
            except LLMError as e:
                progress.detail = str(e)
                return progress.result(RunStatus.ERROR)
            progress.iterations = iteration
            progress.usage = progress.usage + response.usage
            progress.cost_usd = self.budget.cost(progress.usage)
            progress.text = response.text
            messages.append(Message(role=Role.ASSISTANT, text=response.text, tool_calls=response.tool_calls))

            # No tool calls means the model has finished.
            if not response.tool_calls:
                return progress.result(RunStatus.DONE)

            # Over budget: stop before running this reply's tools, which would lead to another call.
            if reason := self.budget.exceeded(progress.usage):
                progress.detail = reason
                return progress.result(RunStatus.BUDGET)

            # Results answer the assistant turn, so they go in the next user turn, in call order.
            results = [await self.registry.dispatch(call) for call in response.tool_calls]
            messages.append(Message(role=Role.USER, tool_results=results))

        return progress.result(RunStatus.MAX_ITER)

    def _request(self, messages: list[Message]) -> Request:
        return Request(
            model=self.model,
            system=self.system_prompt,
            messages=list(messages),
            tools=self.registry.specs(),
            max_tokens=self.max_tokens,
        )
