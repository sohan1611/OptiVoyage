"""Deterministic reconstruction, price response, censoring and leakage checks."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from scipy.special import expit
from scipy.stats import norm
from typer.testing import CliRunner

from optivoyage.cli import app
from optivoyage.data import DatasetStore, HiddenDataError, write_dataset
from optivoyage.demand.evaluation import evaluate_unconstraining
from optivoyage.demand.unconstrain import _fit_em, _fourier, _price_slope, _shrink, unconstrain
from optivoyage.features import build_modeling_table
from optivoyage.twin.simulator import TwinOutput


@pytest.fixture
def hand_store(tmp_path: Path, tiny_twin: TwinOutput) -> DatasetStore:
    product = tiny_twin.catalog.products.iloc[0]["product_id"]
    stays = pd.to_datetime(["2026-01-05", "2026-01-12"])
    events = stays - pd.Timedelta(weeks=4)
    observed = {name: frame.iloc[:0].copy() for name, frame in tiny_twin.observed.items()}
    keys = {"product_id": [product, product], "stay_week": stays}
    observed["searches"] = pd.DataFrame(
        keys | {"search_week": events, "searches": [1000, 1000], "sold_out_searches": [0, 800]}
    )
    observed["bookings"] = pd.DataFrame(
        keys | {"booking_week": events, "units": [100, 20], "avg_price": [1100.0, 1100.0]}
    )
    observed["rate_quotes"] = pd.DataFrame(
        keys | {"quote_week": events, "market_rate": [1000.0, 1000.0]}
    )
    write_dataset(replace(tiny_twin, observed=observed), tmp_path)
    return DatasetStore.open(tmp_path, "tiny")


def test_unconstrain_known_conversion_and_unchanged_open(hand_store: DatasetStore) -> None:
    result = unconstrain(hand_store, "search")
    assert result["observed_bookings"].tolist() == [100, 20]
    assert result["unconstrained_demand"].tolist() == pytest.approx([100, 100])
    assert result["lost_demand_estimate"].tolist() == pytest.approx([0, 80])
    assert result["censored"].tolist() == [False, True]
    assert result["method"].tolist() == ["search", "search"]
    assert result.attrs["log_price_slope"] == 0


def test_unconstrain_shrinkage_weights() -> None:
    result = _shrink(
        np.array([0.1, 0.1, 0.1]), np.array([0.04] * 3), np.array([0.0, 200.0, 1e12]), 200
    )
    assert result[0] == 0.04
    assert result[1] == pytest.approx(0.07)
    assert result[2] == pytest.approx(0.1, abs=1e-10)


def test_unconstrain_price_slope_is_fitted() -> None:
    x = np.linspace(-0.2, 0.2, 101)
    n = np.full(len(x), 100_000.0)
    cells = pd.DataFrame(
        {
            "product_id": "p",
            "bucket": 1,
            "searches": n,
            "log_ratio": x,
            "units": np.rint(n * expit(-3.0 - 4.0 * x)),
            "price_exposure": n * x,
        }
    )
    slope = _price_slope(cells)
    assert slope == pytest.approx(-4, abs=0.15)


def test_unconstrain_price_adjustment_applies_to_sold_out_cells(hand_store: DatasetStore) -> None:
    path = hand_store.path / "observed" / "bookings.parquet"
    bookings = hand_store.table("bookings")
    # Many open observations identify the slope; sold-out prices differ at the
    # same conversion baseline. Product/bucket pools remain unchanged.
    copies = []
    search_copies = []
    quote_copies = []
    for index, ratio in enumerate(np.linspace(0.8, 1.3, 20)):
        stay = pd.Timestamp("2025-01-06") + pd.Timedelta(weeks=index)
        units = round(10000 * expit(-3 - 4 * np.log(ratio)))
        copies.append(
            {
                "product_id": bookings.iloc[0]["product_id"],
                "stay_week": stay,
                "booking_week": stay - pd.Timedelta(weeks=4),
                "units": units,
                "avg_price": float(1000 * ratio),
            }
        )
        search_copies.append(
            {
                "product_id": bookings.iloc[0]["product_id"],
                "stay_week": stay,
                "search_week": stay - pd.Timedelta(weeks=4),
                "searches": 10000,
                "sold_out_searches": 0,
            }
        )
        quote_copies.append(
            {
                "product_id": bookings.iloc[0]["product_id"],
                "stay_week": stay,
                "quote_week": stay - pd.Timedelta(weeks=4),
                "market_rate": 1000.0,
            }
        )
    bookings = pd.concat([bookings, pd.DataFrame(copies)], ignore_index=True)
    bookings.to_parquet(path, index=False)
    for name, extra in (("searches", search_copies), ("rate_quotes", quote_copies)):
        pd.concat([hand_store.table(name), pd.DataFrame(extra)], ignore_index=True).to_parquet(
            hand_store.path / "observed" / f"{name}.parquet",
            index=False,
        )
    low = unconstrain(hand_store)
    bookings.loc[1, "avg_price"] = 1500.0
    bookings.to_parquet(path, index=False)
    high = unconstrain(hand_store)
    assert high.attrs["log_price_slope"] < -1
    assert (
        high.loc[high["censored"], "lost_demand_estimate"].iloc[0]
        < low.loc[low["censored"], "lost_demand_estimate"].iloc[0]
    )


def test_unconstrain_em_converges_and_is_deterministic() -> None:
    stays = pd.Series(pd.date_range("2023-01-02", periods=208, freq="W-MON"))
    design = _fourier(stays)
    residual = norm.ppf((np.arange(208) + 0.5) / 208)
    residual = residual[np.random.default_rng(8).permutation(208)]
    demand = np.exp(design @ np.array([4.5, 0.2, 0.0, 0.0, 0.1, 0.0, 0.0]) + 0.3 * residual)
    censored = demand >= 110
    bookings = np.minimum(demand, 110)
    first = _fit_em(design, bookings, censored)
    second = _fit_em(design, bookings, censored)
    np.testing.assert_array_equal(first[0], second[0])
    assert first[1:] == second[1:]
    assert first[3]
    assert first[2] < 200
    assert first[1] == pytest.approx(0.3, abs=0.05)
    assert first[0][0] == pytest.approx(4.5, abs=0.05)


def test_unconstrain_em_keeps_uncensored_items(hand_store: DatasetStore) -> None:
    result = unconstrain(hand_store, "em")
    assert result["method"].eq("em").all()
    open_rows = ~result["censored"]
    np.testing.assert_array_equal(
        result.loc[open_rows, "unconstrained_demand"], result.loc[open_rows, "observed_bookings"]
    )
    assert (result["unconstrained_demand"] >= result["observed_bookings"]).all()
    assert_frame_equal(result, unconstrain(hand_store, "em"))


def test_unconstrain_does_not_access_hidden(
    hand_store: DatasetStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(self: DatasetStore, name: str) -> pd.DataFrame:
        pytest.fail(f"Hidden data accessed: {name}")

    monkeypatch.setattr(DatasetStore, "hidden", forbidden)
    assert not unconstrain(hand_store).empty
    assert not unconstrain(hand_store, "em").empty


def test_unconstrain_evaluation_requires_opt_in(hand_store: DatasetStore) -> None:
    with pytest.raises(HiddenDataError, match="allow_hidden=True"):
        evaluate_unconstraining(hand_store)


def test_unconstrain_target_join(hand_store: DatasetStore) -> None:
    table = build_modeling_table(hand_store)
    estimates = unconstrain(hand_store).set_index(["product_id", "stay_week"])[
        "unconstrained_demand"
    ]
    frame = table.frame
    observed = frame.merge(estimates.rename("expected"), on=["product_id", "stay_week"])
    assert "target_unconstrained" in table.target_columns
    assert "target_unconstrained" not in table.feature_columns
    np.testing.assert_allclose(observed["target_unconstrained"], observed["expected"])
    assert frame.loc[~frame["is_train"], "target_unconstrained"].isna().all()


def test_unconstrain_missing_logs_falls_back_per_product(
    tmp_path: Path, tiny_twin: TwinOutput
) -> None:
    missing_product = tiny_twin.catalog.products.iloc[0]["product_id"]
    observed = dict(tiny_twin.observed)
    observed["searches"] = observed["searches"].loc[
        observed["searches"]["product_id"] != missing_product
    ]
    write_dataset(replace(tiny_twin, observed=observed), tmp_path)
    store = DatasetStore.open(tmp_path, "tiny")
    result = unconstrain(store)
    assert result.loc[result["product_id"] == missing_product, "method"].eq("em").all()
    assert result.loc[result["product_id"] != missing_product, "method"].eq("search").all()
    with pytest.raises(ValueError, match="unavailable"):
        unconstrain(store, "search")


def test_unconstrain_evaluation_excludes_incomplete_stays(
    tmp_path: Path, tiny_twin: TwinOutput
) -> None:
    truth = tiny_twin.hidden["ground_truth_demand"].copy()
    future = truth["stay_week"] > pd.Timestamp(tiny_twin.config.as_of)
    truth.loc[future, "true_demand"] = 1e12
    write_dataset(tiny_twin, tmp_path)
    store = DatasetStore.open(tmp_path, "tiny", allow_hidden=True)
    original = evaluate_unconstraining(store)
    truth.to_parquet(store.path / "hidden" / "ground_truth_demand.parquet", index=False)
    assert evaluate_unconstraining(store) == original
    assert isinstance(original.to_dict()["raw_bookings"], dict)
    with pytest.raises(FrozenInstanceError):
        original.log_price_slope = 1.0  # type: ignore[misc]


@pytest.mark.parametrize("method", ["auto", "search", "em"])
def test_unconstrain_cli(method: str, tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app,
        ["demand", "unconstrain", "--preset", "tiny", "--method", method, "--root", str(tmp_path)],
    )
    assert result.exit_code == 0, result.output
    assert "Censored recovery" in result.output
    assert "raw bookings" in result.output
    assert "Fitted log-price slope" in result.output


@pytest.mark.parametrize("kappa", [0.0, -1.0, float("nan")])
def test_unconstrain_rejects_invalid_shrinkage(hand_store: DatasetStore, kappa: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        unconstrain(hand_store, kappa=kappa)
