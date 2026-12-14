"""Spending limits for one agent run: total tokens and, when the model has a price, dollars."""

import math
import tomllib
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

from testgen.llm import Usage

_PRICE_KEYS = {"input_per_mtok", "output_per_mtok"}


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """USD per million input and output tokens."""

    input_per_mtok: float
    output_per_mtok: float

    def cost(self, usage: Usage) -> float:
        return (usage.input_tokens * self.input_per_mtok + usage.output_tokens * self.output_per_mtok) / 1e6


class PriceTable:
    """Model prices read from TOML, so prices change by editing a file, not code."""

    def __init__(self, prices: dict[str, ModelPrice]) -> None:
        self._prices = prices

    def get(self, model: str) -> ModelPrice | None:
        return self._prices.get(model)

    @classmethod
    def load(cls, path: Path | None = None) -> "PriceTable":
        """Load path, or the prices.toml shipped with the package."""
        text = path.read_text() if path else files("testgen").joinpath("prices.toml").read_text()
        return cls.from_toml(text)

    @classmethod
    def from_toml(cls, text: str) -> "PriceTable":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"prices file is not valid TOML: {e}") from e
        models = data.get("models", {})
        if not isinstance(models, dict):
            raise ValueError("prices file: [models] must be a table")
        return cls({name: _parse_price(name, entry) for name, entry in models.items()})


def _parse_price(name: str, entry: Any) -> ModelPrice:
    if not isinstance(entry, dict) or set(entry) != _PRICE_KEYS:
        raise ValueError(f"prices file: model {name!r} needs exactly {sorted(_PRICE_KEYS)}")
    values = []
    for key in ("input_per_mtok", "output_per_mtok"):
        value = entry[key]
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or value < 0
            or not math.isfinite(value)
        ):
            raise ValueError(f"prices file: {name}.{key} must be a non-negative number")
        values.append(float(value))
    return ModelPrice(*values)


@dataclass(frozen=True, slots=True)
class Budget:
    """Limits for one run. None means no limit.

    max_tokens counts input plus output tokens over all model calls. Every call resends the whole
    history, so input tokens grow quickly as the run goes on.
    """

    max_tokens: int | None = None
    max_cost_usd: float | None = None
    price: ModelPrice | None = None

    def __post_init__(self) -> None:
        if self.max_cost_usd is not None and self.price is None:
            raise ValueError("a cost budget needs the model's price")

    def cost(self, usage: Usage) -> float | None:
        return self.price.cost(usage) if self.price else None

    def exceeded(self, usage: Usage) -> str | None:
        """Why usage is over budget, or None if it is within it."""
        total = usage.input_tokens + usage.output_tokens
        if self.max_tokens is not None and total > self.max_tokens:
            return f"token budget exceeded: {total} tokens used, limit {self.max_tokens}"
        cost = self.cost(usage)
        if self.max_cost_usd is not None and cost is not None and cost > self.max_cost_usd:
            return f"cost budget exceeded: ${cost:.4f} spent, limit ${self.max_cost_usd:.2f}"
        return None
