"""Seasonal strategy backtests: contract, determinism, feasibility, accounting, leakage."""

import json
import shutil
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
import yaml
from numpy.typing import NDArray
from typer.testing import CliRunner

from optivoyage.backtest import (
    BacktestReport,
    BacktestRequest,
    SeasonId,
    SeasonSpec,
    StrategyId,
    run_backtest,
    supported_seasons,
)
from optivoyage.backtest.evaluate import (
    Realized,
    evaluation_store,
    realized_outcomes,
    realized_result,
)
from optivoyage.backtest.point_in_time import SeasonContext, build_point_in_time
from optivoyage.backtest.runner import decide
from optivoyage.backtest.seasons import _peak_seasons, resolve_seasons
from optivoyage.cli import app
from optivoyage.data import ensure_dataset
from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.demand.remaining import estimate_remaining, fit_pickup_profiles, net_on_books
from optivoyage.domain.time import week_start
from optivoyage.pipeline import planning
from optivoyage.twin.simulator import EVENT_WEEKS, TwinOutput

BUDGET = 50_000_000.0
CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi-v1.yaml"
DEST_SHARE, SUPPLIER_SHARE = 0.25, 0.2

# Fixed-seed 12-week decisions with open quotes, INR (realized profit, spend) in StrategyId order.
PRESET_OUTCOMES = {
    "tiny": {
        "summer_2026": (
            (877498.9511064738, 13347910.288512584),
            (-503050.7412479818, 19168506.695618734),
            (1273515.7383705731, 8683516.557313219),
            (1052845.0550016956, 6859329.807386351),
            (2162828.3708585277, 13349290.262213755),
        ),
    },
    "small": {
        "summer_2025": (
            (5241181.224309884, 42797612.85691042),
            (4933932.45769041, 38603138.298112966),
            (7008767.794899546, 49994806.68502494),
            (6921442.118006498, 49999751.53076123),
            (10689883.521215044, 49999885.35766345),
        ),
        "diwali_2025": (
            (6491197.868003108, 47822431.11804085),
            (6783341.033758439, 47699766.85487494),
            (7431806.892364152, 44818230.13147245),
            (6525433.465530328, 38961810.73932423),
            (10587666.047695145, 49999761.61295925),
        ),
        "christmas_2025": (
            (5922799.859976761, 46296178.62549882),
            (5960859.44797232, 45906522.7449993),
            (6069253.949458554, 49993500.57093543),
            (5988203.944286428, 49999967.60884565),
            (9729432.83297401, 49999966.799879156),
        ),
        "summer_2026": (
            (5079143.5326205045, 38079815.024909295),
            (5892623.473905332, 39620026.61056184),
            (8333395.02966588, 49999267.6263845),
            (8247715.639387719, 49972051.69397723),
            (11871176.660540737, 49999847.24766085),
        ),
    },
}


def _assert_preset_outcomes(report: BacktestReport, preset: str) -> None:
    expected = PRESET_OUTCOMES[preset]
    assert [season.value for season in report.request.seasons] == list(expected)
    for row in report.results:
        index = tuple(StrategyId).index(row.strategy)
        profit, spend = expected[row.season.value][index]
        assert row.realized_profit == pytest.approx(profit, rel=1e-8, abs=1e-5)
        assert row.spend == pytest.approx(spend, rel=1e-8, abs=1e-5)


def _run_with_open_offer_checks(store: DatasetStore, backtest: BacktestRequest) -> BacktestReport:
    def check_decision(
        strategy: StrategyId,
        context: SeasonContext,
        request: BacktestRequest,
        *,
        destination_share: float,
        supplier_share: float,
        realized: Realized | None = None,
    ) -> NDArray[np.int64]:
        quantity = decide(
            strategy,
            context,
            request,
            destination_share=destination_share,
            supplier_share=supplier_share,
            realized=realized,
        )
        bought = context.items.loc[quantity > 0, "buy_by"]
        assert bought.ge(context.window.decision_date).all(), (context.window.season, strategy)
        return quantity

    with patch("optivoyage.backtest.runner.decide", new=check_decision):
        report = run_backtest(store, backtest)
    assert {row.season for row in report.results if row.spend > 0} == set(backtest.seasons)
    return report


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> Path:
    path: Path = tmp_path_factory.mktemp("backtest")
    write_dataset(tiny_twin, path)
    return path


@pytest.fixture(scope="module")
def store(root: Path) -> DatasetStore:
    return DatasetStore.open(root, "tiny")


@pytest.fixture(scope="module")
def request_(store: DatasetStore) -> BacktestRequest:
    return BacktestRequest(budget=BUDGET, seed=7, seasons=supported_seasons(store))


@pytest.fixture(scope="module")
def report(store: DatasetStore, request_: BacktestRequest) -> BacktestReport:
    return _run_with_open_offer_checks(store, request_)


@pytest.fixture(scope="module")
def context(store: DatasetStore) -> SeasonContext:
    window = resolve_seasons(store, (SeasonId.SUMMER_2026,))[0]
    return build_point_in_time(store, window, seed=7)


def test_earlier_decision_updates_window_refit_and_supply(
    store: DatasetStore, request_: BacktestRequest
) -> None:
    season = (SeasonId.SUMMER_2026,)
    assert request_.to_dict()["decision_lead_weeks"] == 12
    baseline = resolve_seasons(store, season)[0]
    request = BacktestRequest(budget=BUDGET, seed=7, seasons=season, decision_lead_weeks=16)
    assert request.to_dict()["decision_lead_weeks"] == 16
    window = resolve_seasons(store, season, decision_lead_weeks=request.decision_lead_weeks)[0]
    assert window.weeks == baseline.weeks
    assert baseline.decision_date - window.decision_date == pd.Timedelta(weeks=4)

    context = build_point_in_time(store, window, seed=request.seed)
    assert set(context.features.frame["decision_lead"]) == {4, 8, 12} | set(
        range(16, 16 + len(window.weeks))
    )
    assert (context.items["decision_week"] == window.decision_date).all()
    assert (context.items["offer_week"] < window.decision_date).all()
    assert pd.Timestamp(context.snapshot.config.as_of) == window.decision_date - pd.Timedelta(
        weeks=1
    )


def test_decision_lead_filters_data_driven_windows(store: DatasetStore) -> None:
    initial = _peak_seasons(store)
    earlier = _peak_seasons(store, decision_lead_weeks=30)
    assert initial
    assert earlier
    first = week_start(store.config.history_start)
    threshold = first + pd.Timedelta(weeks=30 + 26)
    assert any(pd.Timestamp(season.start) < threshold for season in initial)
    assert all(pd.Timestamp(season.start) >= threshold for season in earlier)
    assert all(
        window.decision_date >= first + pd.Timedelta(weeks=26)
        for window in resolve_seasons(store, earlier, decision_lead_weeks=30)
    )
    with pytest.raises(ValueError, match="Unavailable seasons"):
        resolve_seasons(store, initial, decision_lead_weeks=30)


def test_opening_week_without_visible_supply_has_zero_spend(
    store: DatasetStore, root: Path, tmp_path: Path
) -> None:
    report = run_backtest(
        store,
        BacktestRequest(
            budget=BUDGET,
            seed=7,
            seasons=(SeasonId.SUMMER_2026,),
            decision_lead_weeks=20,
        ),
    )
    assert {row.strategy for row in report.results} == set(StrategyId)
    assert all(row.spend == row.realized_profit == 0 for row in report.results)
    assert all(row.share_of_oracle == 0 for row in report.summary)
    output = tmp_path / "backtest.json"
    cli_result = CliRunner().invoke(
        app,
        [
            "backtest",
            "strategies",
            "--preset",
            "tiny",
            "--root",
            str(root),
            "--decision-lead-weeks",
            "20",
            "--output",
            str(output),
        ],
    )
    assert cli_result.exit_code == 0, cli_result.output
    assert json.loads(output.read_text(encoding="utf-8")) == report.to_dict()


@pytest.mark.parametrize("lead", [0, -1, True, 2.5])
def test_decision_lead_must_be_positive_integer(lead: int) -> None:
    with pytest.raises(ValueError, match="decision_lead_weeks"):
        BacktestRequest(budget=BUDGET, seed=7, decision_lead_weeks=lead)


def _decisions(context: SeasonContext, realized: Realized | None = None) -> dict[str, np.ndarray]:
    request = BacktestRequest(budget=BUDGET, seed=7)
    return {
        strategy.value: decide(
            strategy,
            context,
            request,
            destination_share=DEST_SHARE,
            supplier_share=SUPPLIER_SHARE,
            realized=realized,
        )
        for strategy in StrategyId
        if realized is not None or strategy is not StrategyId.ORACLE
    }


def test_supported_and_unavailable_seasons(store: DatasetStore) -> None:
    # Tiny history starts 2025-01-06: only summer 2026 has a full prior year.
    assert supported_seasons(store) == (SeasonId.SUMMER_2026,)
    with pytest.raises(ValueError, match=r"diwali_2024.*christmas_2025"):
        run_backtest(
            store,
            BacktestRequest(
                budget=BUDGET, seed=7, seasons=(SeasonId.DIWALI_2024, SeasonId.CHRISTMAS_2025)
            ),
        )
    window = resolve_seasons(store, (SeasonId.SUMMER_2026,))[0]
    assert window.decision_date == window.weeks[0] - pd.Timedelta(weeks=12)
    assert all(week.weekday() == 0 for week in window.weeks)


def test_request_validation() -> None:
    for kwargs in (
        {"budget": 0, "seed": 1},
        {"budget": 1, "seed": -1},
        {"budget": 1, "seed": 1, "strategies": ()},
        {"budget": 1, "seed": 1, "seasons": (SeasonId.SUMMER_2026, SeasonId.SUMMER_2026)},
        {"budget": 1, "seed": 1, "risk_aversion": -1},
    ):
        with pytest.raises(ValueError, match="must"):
            BacktestRequest(**kwargs)  # type: ignore[arg-type]


def test_contract_mapping(report: BacktestReport) -> None:
    schemas = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    payload = report.to_dict()
    assert set(payload) == set(schemas["BacktestReport"]["required"])
    assert payload["simulated"] is True
    assert set(payload["request"]) == set(schemas["BacktestRequest"]["properties"])
    for row in payload["results"]:
        assert set(row) == set(schemas["BacktestResult"]["required"])
        assert row["strategy"] in schemas["StrategyId"]["enum"]
        assert row["season"] in schemas["SeasonId"]["enum"]
        assert isinstance(row["unsold_units"], int)
        assert isinstance(row["lost_sales_units"], int)
    for row in payload["summary"]:
        assert set(row) == set(schemas["BacktestSummary"]["required"])
    assert len(payload["results"]) == len(StrategyId) * len(report.request.seasons)


def test_determinism(
    store: DatasetStore, request_: BacktestRequest, report: BacktestReport
) -> None:
    assert run_backtest(store, request_).to_dict() == report.to_dict()


def test_eight_week_output_is_byte_identical_with_long_lead_pickup(
    store: DatasetStore, request_: BacktestRequest
) -> None:
    legacy_request = replace(request_, decision_lead_weeks=8)
    window = resolve_seasons(store, legacy_request.seasons, decision_lead_weeks=8)[0]
    assert (window.weeks[-1] - window.decision_date) / pd.Timedelta(weeks=1) >= 12
    assert "decision_lead_weeks" not in legacy_request.to_dict()
    report = run_backtest(store, legacy_request)
    alternate = run_backtest(store, replace(legacy_request, long_lead_pickup=True))
    assert json.dumps(alternate.to_dict()).encode() == json.dumps(report.to_dict()).encode()


def test_tiny_preset_numeric_regression(report: BacktestReport) -> None:
    _assert_preset_outcomes(report, "tiny")


def test_oracle_bounds_every_strategy_and_summary(report: BacktestReport) -> None:
    by_season: dict[SeasonId, dict[StrategyId, float]] = {}
    for row in report.results:
        by_season.setdefault(row.season, {})[row.strategy] = row.realized_profit
        assert row.spend <= BUDGET + 1e-6
        assert 0 <= row.sell_through <= 1
        assert (row.cvar_95 is None) == (row.strategy is StrategyId.ORACLE)
    for profits in by_season.values():
        oracle = profits[StrategyId.ORACLE]
        assert all(value <= oracle + 1e-6 * max(1.0, abs(oracle)) for value in profits.values())
    summary = {row.strategy: row for row in report.summary}
    assert summary[StrategyId.ORACLE].share_of_oracle == pytest.approx(1.0)
    for strategy, row in summary.items():
        rows = [r for r in report.results if r.strategy is strategy]
        assert row.total_realized_profit == pytest.approx(sum(r.realized_profit for r in rows))
        assert row.worst_season_profit == min(r.realized_profit for r in rows)


def test_every_strategy_is_feasible(context: SeasonContext, store: DatasetStore) -> None:
    realized = realized_outcomes(evaluation_store(store), context.items)
    items = context.items
    cost = items["unit_cost"].to_numpy(float)
    for name, q in _decisions(context, realized).items():
        assert q.dtype == np.int64, name
        assert (q >= 0).all(), name
        assert (q <= items["available_units"].to_numpy()).all(), name
        assert (q % items["lot_size"].to_numpy() == 0).all(), name
        assert ((q == 0) | (q >= items["min_units"].to_numpy())).all(), name
        spend = q * cost
        assert spend.sum() <= BUDGET + 1e-6, name
        for column, share in (("destination_id", DEST_SHARE), ("supplier_id", SUPPLIER_SHARE)):
            groups = pd.Series(spend).groupby(items[column].to_numpy()).sum()
            assert (groups <= share * BUDGET + 1e-6).all(), (name, column)


def test_point_in_time_quantiles_condition_on_pre_decision_bookings(context: SeasonContext) -> None:
    items = context.items
    # Prediction features use the decision clock, whereas training ends one week earlier.
    from optivoyage.backtest.point_in_time import _DecisionStore
    from optivoyage.features.modeling import build_modeling_table

    prediction_store = _DecisionStore(
        context.snapshot.path,
        context.snapshot.manifest,
        context.snapshot.config.model_copy(update={"as_of": context.window.decision_date.date()}),
        validate=context.snapshot.validate,
    )
    travel_leads = {
        (week - context.window.decision_date).days // 7 for week in context.window.weeks
    }
    leads = tuple(sorted({4, 8, 12} | travel_leads))
    future = build_modeling_table(prediction_store, decision_leads=leads).frame
    future = future.loc[
        future["stay_week"].isin(context.window.weeks)
        & future["decision_week"].eq(context.window.decision_date)
    ]
    total = items[["product_id", "travel_week"]].merge(
        context.model.predict(future).rename(columns={"stay_week": "travel_week"}),
        on=["product_id", "travel_week"],
        validate="one_to_one",
    )
    booked = net_on_books(
        items,
        context.snapshot.table("bookings"),
        context.snapshot.table("cancellations"),
        as_of=context.window.decision_date,
    )
    assert (booked > 0).any()
    np.testing.assert_array_equal(items["on_books"], booked)
    total["on_books"] = booked
    total["destination_id"] = items["destination_id"].to_numpy()
    total["kind"] = items["kind"].to_numpy()
    profiles = fit_pickup_profiles(
        context.snapshot, max_lead=context.snapshot.config.dynamics.max_lead_weeks
    )
    np.testing.assert_allclose(
        items[QUANTILE_COLUMNS],
        estimate_remaining(total, profiles, as_of=pd.Timestamp(context.snapshot.config.as_of)),
    )
    np.testing.assert_allclose(context.scenario_inputs().marginals.values, items[QUANTILE_COLUMNS])


def test_named_destination_scope_and_region_label_invariance(
    context: SeasonContext, store: DatasetStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = str(context.items["destination_id"].iloc[0])
    explicit = SeasonSpec(
        "destination-peak",
        context.window.weeks[0].date(),
        context.window.weeks[-1].date(),
        (destination,),
    )
    window = resolve_seasons(store, (explicit,))[0]
    scoped = build_point_in_time(store, window, seed=7)
    expected = context.items.loc[context.items["destination_id"].eq(destination)].reset_index(
        drop=True
    )
    pd.testing.assert_frame_equal(scoped.items, expected)
    original_table = DatasetStore.table

    def renamed(self: DatasetStore, name: str) -> pd.DataFrame:
        frame = original_table(self, name)
        if name == "destinations":
            frame["region"] = "label-" + frame["region"]
        elif name == "calendar_events":
            regional = frame["scope"].eq("region")
            frame.loc[regional, "scope_value"] = "label-" + frame.loc[regional, "scope_value"]
        return frame

    monkeypatch.setattr(DatasetStore, "table", renamed)
    renamed_context = build_point_in_time(store, window, seed=7)
    pd.testing.assert_frame_equal(
        renamed_context.items.drop(columns="region"), scoped.items.drop(columns="region")
    )
    original = scoped.scenario_inputs().draw(n_scenarios=128, seed=8)
    relabeled = renamed_context.scenario_inputs().draw(n_scenarios=128, seed=8)
    for column in ("demand", "price_multiplier", "cost_multiplier"):
        np.testing.assert_array_equal(getattr(original, column), getattr(relabeled, column))


def test_realized_demand_counts_post_decision_arrivals_for_every_strategy(
    context: SeasonContext, store: DatasetStore
) -> None:
    hidden = evaluation_store(store)
    keys = context.items[["product_id", "travel_week", "decision_week"]].rename(
        columns={"travel_week": "stay_week"}
    )
    future = hidden.table("bookings").merge(keys, on=["product_id", "stay_week"])
    future = future.loc[future["booking_week"] >= future["decision_week"]]
    cancels = hidden.table("cancellations").merge(keys, on=["product_id", "stay_week"])
    cancels = cancels.loc[cancels["cancel_week"] >= cancels["decision_week"]]
    index = pd.MultiIndex.from_frame(keys[["product_id", "stay_week"]])
    accepted = (
        future.groupby(["product_id", "stay_week"])["units"].sum().reindex(index, fill_value=0)
    )
    cancelled = (
        cancels.groupby(["product_id", "stay_week"])["units"].sum().reindex(index, fill_value=0)
    )
    expected = np.maximum(0, accepted.to_numpy(float) - cancelled.to_numpy(float))
    realized = realized_outcomes(hidden, context.items)
    np.testing.assert_array_equal(realized.demand, expected)
    # Neither an old total-demand forecast nor previously served bookings changes arrivals.
    changed = realized_outcomes(hidden, context.items.assign(on_books=1_000_000))
    np.testing.assert_array_equal(changed.demand, expected)
    # The shared evaluator defines the demand ceiling even for perfect foresight.
    for strategy, q in _decisions(context, realized).items():
        result = realized_result(
            StrategyId(strategy), context.window.season, context.items, q, realized, None
        )
        sold = np.where(
            realized.price >= context.items["salvage_value"], np.minimum(q, expected), 0
        )
        assert result.unsold_units == int(np.rint((q - sold).sum()))


def test_accounting_identities() -> None:
    items = pd.DataFrame(
        {
            "unit_cost": [100.0, 50.0, 80.0],
            "salvage_value": [20.0, 10.0, 90.0],
        }
    )
    realized = Realized(demand=np.array([5.0, 0.0, 10.0]), price=np.array([150.0, 70.0, 85.0]))
    result = realized_result(
        StrategyId.ORACLE,
        SeasonId.SUMMER_2026,
        items,
        np.array(
            [
                8,
                4,
                0,
            ]
        ),
        realized,
        None,
    )
    # Row 1 sells 5 of 8 at 150 and salvages 3 at 20; row 2 sells nothing, salvages 4 at 10.
    assert result.spend == 8 * 100 + 4 * 50
    assert result.realized_profit == 5 * 150 + 3 * 20 + 4 * 10 - result.spend
    assert result.unsold_units == 7
    assert result.unsold_cost == 3 * 100 + 4 * 50
    assert result.sell_through == pytest.approx(5 / 12)
    assert result.lost_sales_units == 0  # demand above purchases only counts on stocked rows
    # Prices below salvage are withheld: row 3 salvages everything.
    withheld = realized_result(
        StrategyId.ORACLE, SeasonId.SUMMER_2026, items, np.array([0, 0, 10]), realized, None
    )
    assert withheld.realized_profit == 10 * 90 - 10 * 80
    assert withheld.sell_through == 0


def test_no_leakage_after_the_decision_date(
    root: Path, store: DatasetStore, context: SeasonContext, tmp_path: Path
) -> None:
    window = context.window
    copy = tmp_path / "datasets" / store.path.name
    shutil.copytree(store.path, copy)
    for table, week in EVENT_WEEKS.items():
        path = copy / "observed" / f"{table}.parquet"
        frame = pd.read_parquet(path)
        late = frame[week] >= window.decision_date
        for column in frame.columns:
            if column in {"units", "searches", "sold_out_searches"}:
                frame.loc[late, column] = frame.loc[late, column] * 3
            elif column in {"avg_price", "rate", "market_rate", "unit_cost"}:
                frame.loc[late, column] = frame.loc[late, column] * 1.7
        if table == "allotment_offers":
            frame = frame.loc[~late]
        frame.to_parquet(path, index=False)
    perturbed = DatasetStore.open(tmp_path, store.path.name)
    other = build_point_in_time(perturbed, window, seed=7)
    pd.testing.assert_frame_equal(other.items, context.items)
    baseline = _decisions(context)
    for name, q in _decisions(other).items():
        np.testing.assert_array_equal(q, baseline[name], err_msg=name)


def test_future_and_hidden_mutations_change_evaluation_only(
    store: DatasetStore,
    context: SeasonContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decisions ignore later observations and hidden truth, while evaluation sees the change."""
    window = context.window
    copy = tmp_path / "datasets" / store.path.name
    shutil.copytree(store.path, copy)
    measures = {
        "searches": ("searches", "sold_out_searches"),
        "bookings": ("units", "avg_price"),
        "cancellations": ("units",),
        "rate_quotes": ("market_rate",),
        "allotment_offers": ("available_units", "unit_cost"),
        "fx_rates": ("inr_per_unit",),
        "trend_index": ("index",),
    }
    for table, week in EVENT_WEEKS.items():
        path = copy / "observed" / f"{table}.parquet"
        frame = pd.read_parquet(path)
        late = frame[week] >= window.decision_date
        for column in measures[table]:
            frame.loc[late, column] = frame.loc[late, column] * 3 + 1
        frame.to_parquet(path, index=False)
    hidden_files = sorted((copy / "hidden").glob("*.parquet"))
    assert hidden_files
    for path in hidden_files:
        frame = pd.read_parquet(path)
        floats = [name for name in frame.columns if pd.api.types.is_float_dtype(frame[name])]
        frame[floats] = frame[floats] * 5.0
        frame.to_parquet(path, index=False)
    perturbed = DatasetStore.open(tmp_path, store.path.name)
    other = build_point_in_time(perturbed, window, seed=7)
    pd.testing.assert_frame_equal(other.items, context.items)
    baseline = _decisions(context)
    for name, q in _decisions(other).items():
        np.testing.assert_array_equal(q, baseline[name], err_msg=name)
    monkeypatch.setattr(planning, "load_latest", lambda _: context.model)
    original_planning = planning.PlanningContext.build(context.snapshot, forecaster="lightgbm")
    monkeypatch.setattr(planning, "load_latest", lambda _: other.model)
    changed_planning = planning.PlanningContext.build(other.snapshot, forecaster="lightgbm")
    pd.testing.assert_frame_equal(original_planning.forecast_frame, changed_planning.forecast_frame)
    params = planning.PlanParameters(budget=BUDGET)
    original_plan = original_planning.make_plan(params)
    changed_plan = changed_planning.make_plan(params)
    assert original_plan.lines
    assert original_plan.lines == changed_plan.lines
    line = original_plan.lines[0]
    drivers = original_planning.item_forecast(line.product_id, line.travel_week)["drivers"]
    assert drivers
    assert drivers == changed_planning.item_forecast(line.product_id, line.travel_week)["drivers"]
    # The mutation is real: realized evaluation after the decision date changes.
    before = realized_outcomes(evaluation_store(store), context.items)
    after = realized_outcomes(evaluation_store(perturbed), other.items)
    assert not np.array_equal(before.demand, after.demand)


@pytest.mark.slow
def test_small_preset_backtest(tmp_path: Path) -> None:
    store = ensure_dataset("small", tmp_path)
    seasons = supported_seasons(store)
    assert seasons == (
        SeasonId.SUMMER_2025,
        SeasonId.DIWALI_2025,
        SeasonId.CHRISTMAS_2025,
        SeasonId.SUMMER_2026,
    )
    started = perf_counter()
    report = _run_with_open_offer_checks(
        store, BacktestRequest(budget=BUDGET, seed=7, seasons=seasons)
    )
    _assert_preset_outcomes(report, "small")
    seconds = perf_counter() - started
    summary = {row.strategy: row for row in report.summary}
    for row in report.summary:
        print(
            f"{row.strategy.value:18s} total {row.total_realized_profit:>14,.0f} "
            f"ROI {row.mean_roi:6.1%} share {row.share_of_oracle:6.1%}"
        )
    print(f"{len(seasons)} seasons in {seconds:.1f} s")
    model_based = (StrategyId.NEWSVENDOR_GREEDY, StrategyId.OPTIVOYAGE)
    history = (StrategyId.NAIVE_LAST_YEAR, StrategyId.PROPORTIONAL)
    for strategy in model_based:
        for baseline in history:
            assert (
                summary[strategy].total_realized_profit > summary[baseline].total_realized_profit
            ), (strategy, baseline)
    assert seconds < 600
