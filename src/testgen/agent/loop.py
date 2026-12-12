from testgen.agent.result import RunResult, RunStatus
from testgen.llm import Client, Message, Request, Role, Usage
from testgen.tools import ToolRegistry


class Agent:
    """Runs the model-tool loop until the model stops calling tools or max_iter is reached."""

    def __init__(
        self,
        client: Client,
        registry: ToolRegistry,
        model: str,
        system_prompt: str,
        max_iter: int = 20,
        max_tokens: int = 4096,
    ) -> None:
        self.client = client
        self.registry = registry
        self.model = model
        self.system_prompt = system_prompt
        self.max_iter = max_iter
        self.max_tokens = max_tokens

    async def run(self, task: str) -> RunResult:
        messages: list[Message] = [Message(role=Role.USER, text=task)]
        usage = Usage(input_tokens=0, output_tokens=0)
        text = ""

        for iteration in range(1, self.max_iter + 1):
            response = await self.client.complete(self._request(messages))
            usage = usage + response.usage
            text = response.text
            messages.append(Message(role=Role.ASSISTANT, text=response.text, tool_calls=response.tool_calls))

            # No tool calls means the model has finished.
            if not response.tool_calls:
                return RunResult(
                    status=RunStatus.DONE, text=text, iterations=iteration, usage=usage, messages=messages
                )

            # Results answer the assistant turn, so they go in the next user turn, in call order.
            results = [await self.registry.dispatch(call) for call in response.tool_calls]
            messages.append(Message(role=Role.USER, tool_results=results))

        return RunResult(
            status=RunStatus.MAX_ITER, text=text, iterations=self.max_iter, usage=usage, messages=messages
        )

    def _request(self, messages: list[Message]) -> Request:
        return Request(
            model=self.model,
            system=self.system_prompt,
            messages=list(messages),
            tools=self.registry.specs(),
            max_tokens=self.max_tokens,
        )
