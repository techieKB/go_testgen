from dataclasses import dataclass, field
from typing import Protocol

from testgen.llm import Usage


class ReviewError(Exception):
    """The review itself could not be done (helper failed to build, reviewer reply unusable)."""


@dataclass(frozen=True, slots=True)
class Finding:
    """One problem the static stage found in a test file."""

    file: str
    line: int
    test: str
    rule: str
    message: str

    def describe(self) -> str:
        where = f"{self.file}:{self.line} {self.test}" if self.test else (self.file or "package")
        return f"- {where}: {self.message}"


@dataclass(frozen=True, slots=True)
class ReviewResult:
    accepted: bool
    feedback: str = ""  # what to fix, written for the agent; empty when accepted
    stage: str = ""  # which stage rejected: "static" or "llm"
    note: str = ""  # something the user should know, e.g. a stage that was skipped
    usage: Usage = field(default_factory=lambda: Usage(input_tokens=0, output_tokens=0))


class Reviewer(Protocol):
    async def review(self) -> ReviewResult: ...
