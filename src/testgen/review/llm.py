"""Stage 2: a model reads the source and the tests and judges whether the tests would catch bugs."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testgen.llm import Client, Message, Request, Role, Usage
from testgen.prompts import load_reviewer_prompt
from testgen.review.result import ReviewError
from testgen.review.static import find_test_files
from testgen.tools.guards import MAX_READ_BYTES, truncate_middle

MAX_PROMPT_CHARS = 120_000


class Issue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    test: str
    problem: str


class Verdict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    verdict: Literal["accept", "reject"]
    issues: list[Issue] = Field(default_factory=list)


# Written out by hand, without $ref, so every structured-output backend can follow it.
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["accept", "reject"]},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"test": {"type": "string"}, "problem": {"type": "string"}},
                "required": ["test", "problem"],
            },
        },
    },
    "required": ["verdict", "issues"],
}


class LLMReviewer:
    def __init__(self, client: Client, model: str, root: Path, max_tokens: int = 2048) -> None:
        self.client = client
        self.model = model
        self.root = root.resolve()
        self.max_tokens = max_tokens

    async def check(self) -> tuple[Verdict, Usage]:
        messages = [Message(role=Role.USER, text=self._review_request())]
        usage = Usage(input_tokens=0, output_tokens=0)
        for attempt in range(2):
            resp = await self.client.complete(
                Request(
                    model=self.model,
                    system=load_reviewer_prompt(),
                    messages=list(messages),
                    max_tokens=self.max_tokens,
                    response_format=VERDICT_SCHEMA,
                )
            )
            usage = usage + resp.usage
            try:
                return Verdict.model_validate_json(resp.text), usage
            except ValidationError as e:
                if attempt == 1:
                    raise ReviewError(f"reviewer reply is not a valid verdict: {e}") from e
                messages += [
                    Message(role=Role.ASSISTANT, text=resp.text),
                    Message(
                        role=Role.USER,
                        text=f"That reply is not valid. Answer again with only the JSON verdict.\nError: {e}",
                    ),
                ]
        raise AssertionError("unreachable")

    def _review_request(self) -> str:
        tests = find_test_files(self.root)
        test_set = set(tests)
        sources = [p for p in sorted(self.root.rglob("*.go")) if p not in test_set and p.is_file()]
        parts = [
            "## Source files",
            *map(self._file_block, sources),
            "## Test files",
            *map(self._file_block, tests),
        ]
        parts.append("Review the test files against the source files.")
        return truncate_middle("\n\n".join(parts), MAX_PROMPT_CHARS)

    def _file_block(self, path: Path) -> str:
        text = path.read_text(encoding="utf-8", errors="replace")
        return f"### {path.relative_to(self.root)}\n```go\n{truncate_middle(text, MAX_READ_BYTES)}\n```"
