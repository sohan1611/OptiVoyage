"""As-of boundaries, full booking-state invariants and independent deterministic streams."""

from dataclasses import FrozenInstanceError

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from optivoyage.cli import app
from optivoyage.config import SimulationConfig
from optivoyage.contracts import validate
from optivoyage.domain.time import week_start, weeks_between
from optivoyage.twin import TwinOutput, simulate
from optivoyage.twin.demand import build_demand, lead_probability
from optivoyage.twin.simulator import EVENT_WEEKS
from optivoyage.utils.rng import make_rng, spawn


def complete(output: TwinOutput, name: str) -> pd.DataFrame:
    return pd.concat([output.observed[name], output.hidden[f"future_{name}"]], ignore_index=True)


def test_tables_and_as_of_partition(tiny_twin: TwinOutput) -> None:
    as_of = week_start(tiny_twin.config.as_of)
    assert set(tiny_twin.observed) == set(EVENT_WEEKS)
    assert set(tiny_twin.hidden) == {f"future_{name}" for name in EVENT_WEEKS} | {
        "ground_truth_demand",
        "availability",
        "shocks",
        "product_params",
    }
    for name, event in EVENT_WEEKS.items():
        observed = tiny_twin.observed[name]
        future = tiny_twin.hidden[f"future_{name}"]
        assert (observed[event] <= as_of).all()
        assert (future[event] > as_of).all()
        assert validate(name, observed).equals(observed)
        assert validate(f"future_{name}", future).equals(future)
    for name, frame in tiny_twin.hidden.items():
        assert validate(name, frame).equals(frame)
    assert (tiny_twin.observed["bookings"]["stay_week"] > as_of).any()
    assert (
        tiny_twin.observed["searches"]["search_week"] < week_start(tiny_twin.config.history_start)
    ).any()
    assert (complete(tiny_twin, "cancellations")["units"] > 0).all()
    count = (
        len(tiny_twin.catalog.products)
        * len(weeks_between(tiny_twin.config.history_start, tiny_twin.config.horizon_end))
        * (tiny_twin.config.dynamics.max_lead_weeks + 1)
    )
    for name in ("searches", "bookings", "rate_quotes"):
        assert len(complete(tiny_twin, name)) == count
    with pytest.raises(FrozenInstanceError):
        tiny_twin.config = tiny_twin.config


def test_sequential_inventory_and_sell_out_invariants(tiny_twin: TwinOutput) -> None:
    keys = ["product_id", "stay_week"]
    bookings = complete(tiny_twin, "bookings").rename(columns={"booking_week": "week"})
    cancellations = complete(tiny_twin, "cancellations").rename(
        columns={"cancel_week": "week", "units": "cancelled"}
    )
    searches = complete(tiny_twin, "searches").rename(columns={"search_week": "week"})
    state = bookings.merge(cancellations, on=[*keys, "week"], how="left").fillna({"cancelled": 0})
    state = state.merge(searches, on=[*keys, "week"]).merge(
        tiny_twin.hidden["availability"], on=keys
    )
    state = state.sort_values([*keys, "week"])
    state["net_change"] = state["units"] - state["cancelled"]
    closing = state.groupby(keys)["net_change"].cumsum()
    opening = closing - state["net_change"]
    after_acceptance = opening + state["units"]
    assert (closing >= 0).all()
    assert (after_acceptance <= state["available_units"]).all()
    assert (state["cancelled"] <= after_acceptance).all()
    assert (state["sold_out_searches"] <= state["searches"]).all()
    sold_out = state["sold_out_searches"] > 0
    assert sold_out.any()
    assert (after_acceptance[sold_out] == state.loc[sold_out, "available_units"]).all()
    already_full = opening == state["available_units"]
    assert (
        state.loc[already_full, "sold_out_searches"] == state.loc[already_full, "searches"]
    ).all()
    totals = state.groupby(keys)[["units", "cancelled"]].sum()
    truth = tiny_twin.hidden["ground_truth_demand"].set_index(keys).reindex(totals.index)
    assert (truth["true_demand"] >= totals["units"]).all()
    assert (totals["cancelled"] <= totals["units"]).all()


def test_determinism_and_stream_isolation(tiny_twin: TwinOutput) -> None:
    config = tiny_twin.config
    repeated = simulate(config, tiny_twin.catalog)
    for name, table in tiny_twin.observed.items():
        assert table.equals(repeated.observed[name]), name
    for name, table in tiny_twin.hidden.items():
        assert table.equals(repeated.hidden[name]), name
    other = simulate(config.model_copy(update={"seed": config.seed + 1}))
    assert not tiny_twin.observed["searches"].equals(other.observed["searches"])
    quieter = config.model_copy(
        update={"dynamics": config.dynamics.model_copy(update={"rate_noise_sigma": 0.0})}
    )
    changed = simulate(quieter, tiny_twin.catalog)
    for name in (
        "searches",
        "future_searches",
        "ground_truth_demand",
        "shocks",
        "availability",
        "product_params",
    ):
        original = (tiny_twin.observed | tiny_twin.hidden)[name]
        assert original.equals((changed.observed | changed.hidden)[name]), name
    assert not changed.observed["rate_quotes"].equals(tiny_twin.observed["rate_quotes"])


def test_summary_uses_observed_facts(tiny_twin: TwinOutput) -> None:
    summary = tiny_twin.summary()
    for name, frame in (tiny_twin.observed | tiny_twin.hidden).items():
        assert summary[name] == len(frame)
    observed = tiny_twin.observed
    booked = observed["bookings"]["units"].sum()
    assert summary["look_to_book"] == booked / observed["searches"]["searches"].sum()
    assert summary["cancellation_rate"] == observed["cancellations"]["units"].sum() / booked
    groups = observed["searches"].groupby(["product_id", "stay_week"])["sold_out_searches"].max()
    assert summary["sell_out_share"] == (groups > 0).mean()
    assert all(np.isfinite(value) for value in summary.values())


def test_expected_demand_matches_explicit_work_order_formula(tiny_twin: TwinOutput) -> None:
    config = tiny_twin.config
    weeks = weeks_between(config.history_start, config.horizon_end)
    params = tiny_twin.hidden["product_params"]
    surface = build_demand(
        tiny_twin.catalog,
        weeks,
        params,
        tiny_twin.hidden["shocks"],
        spawn(make_rng(config.seed), 11)[1],
    )
    keys = ["product_id", "stay_week"]
    index = pd.MultiIndex.from_product([params["product_id"], weeks], names=keys)
    conversion_params = params.set_index("product_id")
    rates = complete(tiny_twin, "rate_quotes").rename(columns={"quote_week": "week"})
    bookings = complete(tiny_twin, "bookings").rename(columns={"booking_week": "week"})
    joined = bookings.merge(rates, on=[*keys, "week"])
    joined["lead"] = (joined["stay_week"] - joined["week"]).dt.days // 7
    expected = np.zeros(surface.expected.shape)
    for lead in range(config.dynamics.max_lead_weeks + 1):
        rows = joined.loc[joined["lead"] == lead].set_index(keys).reindex(index)
        relative = (rows["avg_price"] / rows["market_rate"]).to_numpy().reshape(expected.shape)
        reference = conversion_params["conv_ref"].to_numpy()[:, None]
        conversion = (
            2 * reference / (1 + np.exp(-config.dynamics.price_elasticity * (relative / 1.10 - 1)))
        )
        expected += (
            surface.intensity
            * lead_probability(surface, lead, config.dynamics)
            * conversion
            / reference
        )
    truth = tiny_twin.hidden["ground_truth_demand"].set_index(keys).reindex(index)
    np.testing.assert_allclose(truth["expected_demand"].to_numpy(), expected.ravel(), rtol=1e-14)


def test_domestic_only_empty_components_and_zero_lead(tiny_twin: TwinOutput) -> None:
    config = SimulationConfig.model_validate(
        tiny_twin.config.model_dump()
        | {
            "destinations": ["goa"],
            "dynamics": {
                "max_lead_weeks": 0,
                "offer_leads": (),
                "cancel_weekly_hazard": 0.0,
                "shock_rate_per_year": 0.0,
            },
        }
    )
    output = simulate(config)
    for name in ("fx_rates", "cancellations", "allotment_offers"):
        assert output.observed[name].empty
        assert output.hidden[f"future_{name}"].empty
        validate(name, output.observed[name])
    assert output.hidden["shocks"].empty
    assert (
        output.observed["bookings"]["booking_week"] == output.observed["bookings"]["stay_week"]
    ).all()
    assert output.summary()["mean_last_minute_premium"] == 0
    assert output.summary()["cancellation_rate"] == 0


def test_twin_cli() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["twin", "--preset", "tiny"])
    assert result.exit_code == 0, result.output
    for label in (
        "Market Twin",
        "Look To Book",
        "Sell Out Share",
        "Cancellation Rate",
        "Simulation time",
    ):
        assert label in result.output
    invalid = runner.invoke(app, ["twin", "--preset", "unknown"])
    assert invalid.exit_code != 0
    assert "Unknown preset" in invalid.output
