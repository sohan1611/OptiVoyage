"""Fresh draws, exact shared accounting, histogram tails and API contract mappings."""

import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
import yaml

from optivoyage.optimize.evaluation import evaluate_portfolio
from optivoyage.risk import list_stress_tests, simulate_plan
from optivoyage.risk.montecarlo import _histogram
from optivoyage.scenarios import generate


def test_accounting_histogram_and_all_contributions(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    draws = inputs.draw(n_scenarios=1003, seed=41)
    evaluation = evaluate_portfolio(items, quantities, draws)
    report = simulate_plan(items, quantities, inputs, 1003, seed=41)
    assert report.plan_id == inputs.plan_id
    assert report.n_scenarios == 1003
    assert report.expected_profit == evaluation.expected_profit
    assert report.std == evaluation.profit_std
    assert report.var_95 == evaluation.var95
    assert report.cvar_95 == evaluation.cvar95
    assert report.prob_loss == evaluation.probability_of_loss
    assert report.expected_sell_through == evaluation.expected_sell_through
    assert report.expected_unsold_units == evaluation.expected_unsold_units
    assert report.expected_unsold_cost == evaluation.expected_unsold_cost
    assert report.expected_lost_sales_units == evaluation.expected_lost_sales
    assert len(report.histogram) == 40
    assert sum(bin_.count for bin_ in report.histogram) == 1003
    assert all(
        left.hi == right.lo
        for left, right in zip(report.histogram[:-1], report.histogram[1:], strict=True)
    )
    assert report.histogram[0].lo == pytest.approx(np.quantile(evaluation.scenario_profit, 0.005))
    assert report.histogram[-1].hi == pytest.approx(np.quantile(evaluation.scenario_profit, 0.995))
    np.testing.assert_allclose(
        np.diff([bin_.lo for bin_ in report.histogram]),
        report.histogram[0].hi - report.histogram[0].lo,
    )
    assert len(report.contributions) == len(items)
    assert [line.line_id for line in report.contributions] == list(items["line_id"])
    assert sum(line.cvar_contribution for line in report.contributions) == pytest.approx(
        report.cvar_95, rel=1e-6
    )
    assert sum(row.cvar_contribution for row in report.by_destination) == pytest.approx(
        report.cvar_95, rel=1e-6
    )
    assert sum(row.expected_profit for row in report.by_destination) == pytest.approx(
        report.expected_profit
    )
    assert sum(row.spend for row in report.by_destination) == pytest.approx(
        (items["unit_cost"] * quantities).sum()
    )
    spend = items["unit_cost"] * quantities
    assert report.largest_destination_spend_share == pytest.approx(
        spend.groupby(items["destination_id"]).sum().max() / spend.sum()
    )
    assert report.largest_supplier_spend_share == pytest.approx(
        spend.groupby(items["supplier_id"]).sum().max() / spend.sum()
    )
    for destination in report.by_destination:
        lines = [
            line
            for line in report.contributions
            if line.destination_id == destination.destination_id
        ]
        assert sum(line.expected_profit for line in lines) == pytest.approx(
            destination.expected_profit
        )
        assert sum(line.cvar_contribution for line in lines) == pytest.approx(
            destination.cvar_contribution
        )


def test_seed_determinism_and_freshness(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    first = simulate_plan(items, quantities, inputs, 251, seed=41, stresses=list_stress_tests())
    assert first == simulate_plan(
        items, quantities, inputs, 251, seed=41, stresses=list_stress_tests()
    )
    assert first != simulate_plan(
        items, quantities, inputs, 251, seed=42, stresses=list_stress_tests()
    )
    in_sample = replace(inputs, in_sample_seed=None).draw(n_scenarios=251, seed=19)
    with patch("optivoyage.risk.inputs.generate", wraps=generate) as fresh:
        out_sample = inputs.draw(n_scenarios=251, seed=41)
    fresh.assert_called_once()
    assert not np.array_equal(in_sample.demand, out_sample.demand)
    with pytest.raises(ValueError, match="in-sample"):
        simulate_plan(items, quantities, inputs, 251, seed=19)


def test_subset_reordering_zero_and_empty(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    selected = items.iloc[[2, 0]]
    report = simulate_plan(selected, quantities[[2, 0]], inputs, 83, seed=22)
    draws = inputs.draw(n_scenarios=83, seed=22)
    evaluation = evaluate_portfolio(selected, quantities[[2, 0]], draws)
    assert report.expected_profit == evaluation.expected_profit
    assert [row.line_id for row in report.contributions] == ["line-c", "line-a"]
    for selected, q in ((items, np.zeros(4)), (items.iloc[:0], [])):
        report = simulate_plan(selected, q, inputs, 83, seed=22)
        assert report.expected_profit == report.std == report.var_95 == report.cvar_95 == 0
        assert sum(bin_.count for bin_ in report.histogram) == 83
        assert report.expected_sell_through == report.expected_unsold_cost == 0
        assert report.largest_destination_spend_share == report.largest_supplier_spend_share == 0


def test_tail_absorption_and_point_mass() -> None:
    profit = np.concatenate(([-1e9], np.linspace(-10, 10, 998), [1e9]))
    bins = _histogram(profit)
    assert sum(bin_.count for bin_ in bins) == len(profit)
    expected, _ = np.histogram(
        np.clip(profit, bins[0].lo, bins[-1].hi), bins=[bins[0].lo, *(bin_.hi for bin_ in bins)]
    )
    assert [bin_.count for bin_ in bins] == list(expected)
    for value in (0.0, -2000.0, 5000.0):
        bins = _histogram(np.full(17, value))
        assert sum(bin_.count for bin_ in bins) == 17
        assert all(bin_.hi > bin_.lo for bin_ in bins)


def _assert_schema(value: object, schema: dict, schemas: dict) -> None:
    if "$ref" in schema:
        _assert_schema(value, schemas[schema["$ref"].split("/")[-1]], schemas)
        return
    kind = schema["type"]
    if kind == "object":
        assert isinstance(value, dict)
        properties = schema.get("properties", {})
        assert set(schema.get("required", [])) <= set(value)
        if properties:
            assert set(value) == set(properties)
            for key, member in value.items():
                _assert_schema(member, properties[key], schemas)
    elif kind == "array":
        assert isinstance(value, list)
        for member in value:
            _assert_schema(member, schema["items"], schemas)
    elif kind == "string":
        assert isinstance(value, str)
        if "enum" in schema:
            assert value in schema["enum"]
    elif kind == "integer":
        assert type(value) is int
    elif kind == "number":
        assert type(value) in (int, float)
    if kind in {"number", "integer"}:
        assert np.isfinite(value)
        assert value >= schema.get("minimum", -np.inf)
        assert value <= schema.get("maximum", np.inf)


def test_contract_mapping_and_frozen_records(risk_case: tuple) -> None:
    items, quantities, inputs = risk_case
    report = simulate_plan(items, quantities, inputs, 111, seed=40, stresses=list_stress_tests())
    path = Path(__file__).resolve().parents[3] / "docs/api/openapi-v1.yaml"
    schemas = yaml.safe_load(path.read_text(encoding="utf-8"))["components"]["schemas"]
    payload = report.to_dict()
    _assert_schema(payload, schemas["RiskReport"], schemas)
    assert json.loads(json.dumps(payload, allow_nan=False)) == payload
    for stress in list_stress_tests():
        _assert_schema(stress.to_dict(), schemas["StressTest"], schemas)
        assert stress.to_dict()["parameters"] == stress.parameters
    for record in (
        report,
        *report.histogram,
        *report.contributions,
        *report.by_destination,
        *report.stress_results,
        *list_stress_tests(),
    ):
        key = next(iter(record.__dataclass_fields__))
        with pytest.raises(FrozenInstanceError):
            setattr(record, key, None)


def test_more_than_fifteen_lines_are_retained(risk_case: tuple) -> None:
    items, _, inputs = risk_case
    many = pd.concat([items.iloc[[0]]] * 20, ignore_index=True)
    many["item_id"] = [f"item-{i}" for i in range(20)]
    many["line_id"] = many["item_id"]
    marginals = type(inputs.marginals).from_quantiles(
        tuple(many["item_id"]), values=np.tile(inputs.marginals.values[0], (20, 1))
    )
    inputs = replace(inputs, items=many, marginals=marginals)
    report = simulate_plan(many, np.full(20, 30), inputs, 50, seed=50)
    assert len(report.contributions) == 20


@pytest.mark.parametrize("count", [0, -1, 50_001, True, 1.5])
def test_invalid_scenario_count(risk_case: tuple, count: int) -> None:
    items, quantities, inputs = risk_case
    with pytest.raises(ValueError, match="n_scenarios"):
        simulate_plan(items, quantities, inputs, count, seed=23)


@pytest.mark.parametrize("seed", [-1, True, 1.5])
def test_invalid_seed(risk_case: tuple, seed: int) -> None:
    items, quantities, inputs = risk_case
    with pytest.raises(ValueError, match="seed"):
        simulate_plan(items, quantities, inputs, 20, seed=seed)
