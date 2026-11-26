"""Central interval scoring units, tail denominators and forecast-based scale groups."""

import pandas as pd
import pytest

from optivoyage.demand.diagnostics import interval_diagnostics


def test_interval_diagnostics_hand_values() -> None:
    frame = pd.DataFrame(
        {
            "actual": [5.0, 10.0, 30.0, 0.0],
            "p10": [6.0, 6.0, 6.0, 0.0],
            "p50": [10.0, 10.0, 10.0, 0.0],
            "p90": [20.0, 20.0, 20.0, 0.0],
            "horizon": [1, 1, 2, 2],
            "date": pd.to_datetime(["2024-01-01", "2024-04-01", "2024-07-01", "2024-10-01"]),
        }
    )
    metrics = interval_diagnostics(frame)
    assert metrics["coverage_p10_p90"] == 0.5
    assert metrics["below_p10"] == metrics["above_p90"] == 0.25
    assert metrics["below_share_of_misses"] == metrics["above_share_of_misses"] == 0.5
    assert metrics["mean_interval_width"] == 10.5
    assert metrics["wape"] == pytest.approx(25 / 45)
    assert metrics["pinball_units"] == pytest.approx((4.9 + 1.4 + 21.4) / 12)
    assert set(metrics["by_scale"]) == {"0", "1"}
    assert set(metrics["by_season"]) == {"Q1", "Q2", "Q3", "Q4"}
    assert set(metrics["by_horizon"]) == {"1", "2"}
    with pytest.raises(ValueError, match="finite"):
        interval_diagnostics(frame.iloc[:0])
