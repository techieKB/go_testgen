from pathlib import Path

import pytest

from testgen.agent.budget import Budget, ModelPrice, PriceTable
from testgen.llm import Usage


def test_model_price_cost_is_per_million_tokens() -> None:
    price = ModelPrice(input_per_mtok=3.0, output_per_mtok=15.0)
    assert price.cost(Usage(input_tokens=1_000_000, output_tokens=500_000)) == pytest.approx(10.5)


def test_price_table_from_toml() -> None:
    table = PriceTable.from_toml(
        """
        [models.big-model]
        input_per_mtok = 3.0
        output_per_mtok = 15.0

        [models."qwen3:8b"]
        input_per_mtok = 0
        output_per_mtok = 0
        """
    )
    assert table.get("big-model") == ModelPrice(3.0, 15.0)
    assert table.get("qwen3:8b") == ModelPrice(0.0, 0.0)
    assert table.get("unknown") is None


@pytest.mark.parametrize(
    "toml",
    [
        "[models.m]\ninput_per_mtok = 1.0\n",
        "[models.m]\ninput_per_mtok = -1.0\noutput_per_mtok = 1.0\n",
        '[models.m]\ninput_per_mtok = "cheap"\noutput_per_mtok = 1.0\n',
        "[models.m]\ninput_per_mtok = 1.0\noutput_per_mtok = 1.0\nextra = 2\n",
        "models = 3\n",
        "not toml at all [[[",
    ],
)
def test_price_table_rejects_bad_files(toml: str) -> None:
    with pytest.raises(ValueError):
        PriceTable.from_toml(toml)


def test_price_table_load_from_path(tmp_path: Path) -> None:
    path = tmp_path / "prices.toml"
    path.write_text("[models.m]\ninput_per_mtok = 1\noutput_per_mtok = 2\n")
    assert PriceTable.load(path).get("m") == ModelPrice(1.0, 2.0)


def test_default_price_table_prices_local_models_at_zero() -> None:
    price = PriceTable.load().get("gemma4")
    assert price is not None
    assert price.cost(Usage(input_tokens=10**9, output_tokens=10**9)) == 0


def test_budget_without_limits_is_never_exceeded() -> None:
    assert Budget().exceeded(Usage(input_tokens=10**12, output_tokens=10**12)) is None


def test_token_budget_counts_input_and_output() -> None:
    budget = Budget(max_tokens=100)
    assert budget.exceeded(Usage(input_tokens=60, output_tokens=40)) is None
    reason = budget.exceeded(Usage(input_tokens=60, output_tokens=41))
    assert reason is not None
    assert "token" in reason
    assert "101" in reason


def test_cost_budget() -> None:
    budget = Budget(max_cost_usd=1.0, price=ModelPrice(input_per_mtok=1.0, output_per_mtok=1.0))
    assert budget.exceeded(Usage(input_tokens=500_000, output_tokens=500_000)) is None
    reason = budget.exceeded(Usage(input_tokens=500_000, output_tokens=500_001))
    assert reason is not None
    assert "$" in reason


def test_cost_budget_needs_a_price() -> None:
    with pytest.raises(ValueError, match="price"):
        Budget(max_cost_usd=1.0)


def test_budget_cost_is_none_without_price() -> None:
    assert Budget().cost(Usage(input_tokens=1, output_tokens=1)) is None
    assert Budget(price=ModelPrice(2.0, 2.0)).cost(Usage(500_000, 500_000)) == pytest.approx(2.0)
