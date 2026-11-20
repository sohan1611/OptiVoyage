"""Analytic recovery-option gains, deadline eligibility and joint exercise accounting."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.risk import value_options


def test_option_values_equal_incremental_expected_profit(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    items = items.copy()
    items["unit_cost"], items["selling_price"], items["salvage_value"] = 60.0, 120.0, 15.0
    items["refund_share"] = 0.8
    draws = inputs.draw(n_scenarios=333, seed=72)
    draws = replace(draws, price_multiplier=np.ones_like(draws.price_multiplier))
    result = value_options(
        items, quantities, draws, as_of=pd.Timestamp("2027-06-01"), resale_discount=0.5
    )
    baseline = evaluate_portfolio(items, quantities, draws)
    release_items = items.assign(salvage_value=48.0)
    resale_items = items.assign(salvage_value=60.0)
    release = evaluate_portfolio(release_items, quantities, draws)
    resale = evaluate_portfolio(resale_items, quantities, draws)
    assert result.release_back_value == pytest.approx(
        release.expected_profit - baseline.expected_profit
    )
    assert result.resale_value == pytest.approx(resale.expected_profit - baseline.expected_profit)
    assert result.total_value == result.resale_value
    unsold = (quantities - np.minimum(quantities, draws.demand)).astype(float)
    np.testing.assert_allclose(
        [line.release_back_value for line in result.per_line], (unsold * 33).mean(axis=0)
    )
    np.testing.assert_allclose(
        [line.resale_value for line in result.per_line], (unsold * 45).mean(axis=0)
    )
    assert sum(line.combined_value for line in result.per_line) == pytest.approx(result.total_value)
    assert result.total_value < result.release_back_value + result.resale_value
    assert isinstance(result.to_dict()["per_line"], list)


def test_options_never_negative_and_worthless_terms_give_zero(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=300, seed=40)
    for refund in (0.0, 0.1, 0.8, 1.0):
        for discount in (0.0, 0.5, 0.99, 1.0):
            result = value_options(
                items.assign(refund_share=refund),
                quantities,
                draws,
                as_of=inputs.as_of,
                resale_discount=discount,
            )
            assert result.release_back_value >= 0
            assert result.resale_value >= 0
            assert result.total_value >= max(result.release_back_value, result.resale_value)
            assert all(
                min(line.release_back_value, line.resale_value, line.combined_value) >= 0
                for line in result.per_line
            )
    worthless = value_options(
        items.assign(refund_share=0.0), quantities, draws, as_of=inputs.as_of, resale_discount=1.0
    )
    assert worthless.release_back_value == worthless.resale_value == worthless.total_value == 0
    expensive_salvage = items.assign(salvage_value=1000.0)
    worthless = value_options(
        expensive_salvage, quantities, draws, as_of=inputs.as_of, resale_discount=0.5
    )
    assert worthless.total_value == 0


def test_release_deadline_is_inclusive_and_expired_option_is_zero(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=20, seed=40)
    deadline = pd.Timestamp("2027-06-21")
    before = value_options(items, quantities, draws, as_of=deadline, resale_discount=1.0)
    assert before.release_back_value > 0
    after = value_options(
        items, quantities, draws, as_of=deadline + pd.Timedelta(days=1), resale_discount=1.0
    )
    assert after.release_back_value == after.total_value == 0


def test_optimal_exercise_withholds_sales_below_refund(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    items = items.assign(unit_cost=60.0, selling_price=20.0, salvage_value=15.0, refund_share=0.8)
    draws = inputs.draw(n_scenarios=23, seed=40)
    draws = replace(draws, price_multiplier=np.ones_like(draws.price_multiplier))
    result = value_options(items, quantities, draws, as_of=inputs.as_of, resale_discount=1.0)
    baseline = evaluate_portfolio(items, quantities, draws)
    flexible = evaluate_portfolio(items.assign(salvage_value=48.0), quantities, draws)
    assert result.release_back_value == pytest.approx(
        flexible.expected_profit - baseline.expected_profit
    )
    assert result.total_value == result.release_back_value


def test_options_alignment_zero_and_empty_portfolios(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=50, seed=40)
    full = value_options(items, quantities, draws, as_of=inputs.as_of)
    selected = value_options(
        items.iloc[[2, 0]],
        quantities[[2, 0]],
        draws,
        as_of=inputs.as_of,
        resale_discount=[0.5, 0.5],
    )
    assert selected.per_line == (full.per_line[2], full.per_line[0])
    zeros = value_options(items, np.zeros(4), draws, as_of=inputs.as_of)
    assert zeros.total_value == 0
    empty = value_options(items.iloc[:0], [], draws, as_of=inputs.as_of)
    assert empty.total_value == 0
    assert empty.per_line == ()


@pytest.mark.parametrize("discount", [-0.1, 1.1, np.nan, [0.5, 0.5], [[0.5] * 4]])
def test_invalid_option_discounts(risk_case: tuple, discount: object) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=5, seed=42)
    with pytest.raises(ValueError, match="resale_discount"):
        value_options(items, quantities, draws, as_of=inputs.as_of, resale_discount=discount)


@pytest.mark.parametrize(
    ("column", "value"),
    [("refund_share", -0.1), ("refund_share", np.nan), ("release_days", -1), ("release_days", 1.5)],
)
def test_invalid_option_terms(risk_case: tuple, column: str, value: float) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=5, seed=42)
    with pytest.raises(ValueError, match=column):
        value_options(items.assign(**{column: value}), quantities, draws, as_of=inputs.as_of)
