"""Public reports scale INR budgets and disclose unsupported historical seasons."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar, cast

import pandas as pd
import pytest

from optivoyage.data.public.evaluate import scaled_budget, seasonal_comparison
from optivoyage.data.store import DatasetStore


class HistoricalStore:
    manifest: ClassVar[dict[str, str]] = {"dataset_type": "imported"}
    config = SimpleNamespace(
        history_start=date(2015, 7, 6),
        as_of=date(2017, 8, 31),
        horizon_end=date(2017, 9, 4),
        seed=7,
    )

    def table(self, name: str) -> pd.DataFrame:
        if name == "products":
            return pd.DataFrame({"product_id": ["hotel-a"], "destination_id": ["lisbon"]})
        if name == "calendar_events":
            return pd.DataFrame(
                {
                    "name": pd.Series([], dtype=str),
                    "kind": pd.Series([], dtype=str),
                    "start_date": pd.Series([], dtype="datetime64[ns]"),
                }
            )
        assert name == "bookings"
        return pd.DataFrame(
            {
                "product_id": ["hotel-a"] * 3,
                "booking_week": pd.to_datetime(["2017-07-03", "2017-07-10", "2017-07-24"]),
                "stay_week": pd.to_datetime(["2017-08-07", "2017-08-14", "2017-08-28"]),
                "units": [10, 20, 999],
                "avg_price": [100.0, 100.0, 999.0],
            }
        )


def test_budget_scales_completed_observations() -> None:
    assert scaled_budget(cast(DatasetStore, HistoricalStore())) == 2250.0


def test_original_dates_do_not_fabricate_seasons() -> None:
    result = seasonal_comparison(cast(DatasetStore, HistoricalStore()), 2250.0)
    assert result["status"] == "unavailable"
    assert result["results"] == []
    assert result["supported_seasons"] == []
    assert len(result["requested_strategies"]) == 5
    assert "coverage" in result["reason"]


def test_evaluation_rejects_non_imported_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage.data.public.evaluate import evaluate

    monkeypatch.setattr(
        DatasetStore, "open", lambda *args: SimpleNamespace(manifest={"dataset_type": "simulated"})
    )
    with pytest.raises(ValueError, match="imported dataset"):
        evaluate(tmp_path, "tiny", tmp_path, tmp_path / "report.json")
