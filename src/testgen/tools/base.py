from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from testgen.llm import ToolSpec


class ToolInput(BaseModel):
    """Base for tool input models: unknown fields and wrong types are rejected, never coerced."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Tool[InputT: BaseModel](ABC):
    """A tool the model can call.

    Subclasses set name, description and input_model, and implement execute.
    The registry validates raw arguments into input_model before execute runs.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    input_model: ClassVar[type[Any]]

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            input_schema=self.input_model.model_json_schema(),
        )

    def parse(self, raw: dict[str, Any]) -> InputT:
        parsed: InputT = self.input_model.model_validate(raw)
        return parsed

    @abstractmethod
    async def execute(self, args: InputT) -> str: ...


class RootedTool[InputT: BaseModel](Tool[InputT]):
    """A tool that works inside one target package directory."""

    def __init__(self, root: Path) -> None:
        self.root = root
