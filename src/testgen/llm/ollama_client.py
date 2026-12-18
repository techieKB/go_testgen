"""Ollama adapter: the only module that imports the ollama SDK."""

import uuid
from typing import Any

import httpx
import ollama

from testgen.llm.errors import LLMError
from testgen.llm.message import Message
from testgen.llm.request import Request
from testgen.llm.response import Response
from testgen.llm.role import Role
from testgen.llm.stop_reason import StopReason
from testgen.llm.tool_call import ToolCall
from testgen.llm.tool_spec import ToolSpec
from testgen.llm.usage import Usage

_DONE_REASONS = {"stop": StopReason.END_TURN, "length": StopReason.MAX_TOKENS}


class OllamaClient:
    """Client backed by a local or remote Ollama server.

    Ollama differs from our neutral types in three ways, handled here:
    - tool calls carry no id, so ids are generated on the way in;
    - tool results are matched to calls by tool name, so ids are mapped back to names;
    - there is no is_error flag, so error results get an "ERROR: " prefix.
    """

    def __init__(
        self, host: str | None = None, timeout: float | None = 300.0, sdk: ollama.AsyncClient | None = None
    ) -> None:
        # host=None lets the SDK read OLLAMA_HOST, defaulting to http://localhost:11434.
        # The SDK's own default timeout is None: wait forever.
        self._sdk = sdk or ollama.AsyncClient(host=host, timeout=timeout)

    async def complete(self, req: Request) -> Response:
        messages = _to_ollama_messages(req)
        tools = [_to_ollama_tool(t) for t in req.tools] or None
        try:
            resp = await self._sdk.chat(
                model=req.model,
                messages=messages,
                tools=tools,
                stream=False,
                options={"num_predict": req.max_tokens},
                format=req.response_format,
            )
        except ollama.ResponseError as e:
            code = e.status_code
            raise LLMError(
                f"ollama: {e.error}", retryable=code == 429 or code >= 500, status_code=code
            ) from e
        except ConnectionError as e:
            raise LLMError(f"ollama: cannot reach server: {e}", retryable=True) from e
        except httpx.TimeoutException as e:
            raise LLMError(f"ollama: request timed out: {e!r}", retryable=True) from e
        return _from_ollama_response(resp)


def _to_ollama_messages(req: Request) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": req.system}]
    names_by_id: dict[str, str] = {}
    for msg in req.messages:
        for call in msg.tool_calls:
            names_by_id[call.id] = call.name
        out.extend(_to_ollama_message(msg, names_by_id))
    return out


def _to_ollama_message(msg: Message, names_by_id: dict[str, str]) -> list[dict[str, Any]]:
    if msg.role is Role.ASSISTANT:
        entry: dict[str, Any] = {"role": "assistant", "content": msg.text}
        if msg.tool_calls:
            entry["tool_calls"] = [
                {"function": {"name": c.name, "arguments": c.args}} for c in msg.tool_calls
            ]
        return [entry]

    # User turn: tool results first (they answer the previous assistant turn), then any text.
    out: list[dict[str, Any]] = []
    for result in msg.tool_results:
        name = names_by_id.get(result.tool_call_id)
        if name is None:
            raise ValueError(f"tool result for unknown tool call id {result.tool_call_id!r}")
        content = f"ERROR: {result.content}" if result.is_error else result.content
        out.append({"role": "tool", "tool_name": name, "content": content})
    if msg.text or not msg.tool_results:
        out.append({"role": "user", "content": msg.text})
    return out


def _to_ollama_tool(spec: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {"name": spec.name, "description": spec.description, "parameters": spec.input_schema},
    }


def _from_ollama_response(resp: ollama.ChatResponse) -> Response:
    calls = [
        ToolCall(id=f"call_{uuid.uuid4().hex[:12]}", name=c.function.name, args=dict(c.function.arguments))
        for c in resp.message.tool_calls or []
    ]
    # Ollama reports "stop" even when the model asked for tools.
    if calls:
        stop = StopReason.TOOL_USE
    else:
        stop = _DONE_REASONS.get(resp.done_reason or "", StopReason.OTHER)
    return Response(
        text=resp.message.content or "",
        tool_calls=calls,
        stop_reason=stop,
        usage=Usage(input_tokens=resp.prompt_eval_count or 0, output_tokens=resp.eval_count or 0),
    )
