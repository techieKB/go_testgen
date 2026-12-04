from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool definition advertised to the model."""

    name: str
    description: str
    input_schema: dict[str, Any]
