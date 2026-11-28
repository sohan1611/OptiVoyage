"""Historical calendar/peak discovery, explicit overrides and unchanged preset windows."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from optivoyage.backtest import BacktestRequest, SeasonId, SeasonSpec, StrategyId, supported_seasons
from optivoyage.backtest.models import BacktestReport
from optivoyage.backtest.seasons import parse_season, resolve_seasons, season_window
from optivoyage.cli import app
from optivoyage.config import SimulationConfig, load_preset
from optivoyage.data.store import DatasetStore
from optivoyage.twin.catalog import build_catalog


class MemoryStore(DatasetStore):
    def __init__(
        self, tables: dict[str, pd.DataFrame], config: SimulationConfig, *, imported: bool = True
    ) -> None:
        super().__init__(
            Path("unused"), {"dataset_type": "imported" if imported else "synthetic"}, config
        )
        object.__setattr__(self, "frames", tables)

    def table(self, name: str) -> pd.DataFrame:
        return self.frames[name].copy()


@pytest.fixture
def historical() -> MemoryStore:
    weeks = pd.date_range("2015-07-06", "2017-08-21", freq="W-MON")
    bookings = pd.DataFrame({"stay_week": weeks, "units": 10})
    for start in ("2015-08-17", "2016-06-06"):
        bookings.loc[
            bookings["stay_week"].isin(pd.date_range(start, periods=4, freq="W-MON")), "units"
        ] = 100
    bookings["booking_week"] = bookings["stay_week"] - pd.Timedelta(weeks=4)
    bookings = pd.concat(
        [bookings.assign(product_id="hotel-a"), bookings.assign(product_id="hotel-b")],
        ignore_index=True,
    )
    config = load_preset("tiny").model_copy(
        update={
            "history_start": date(2015, 7, 6),
            "as_of": date(2017, 8, 27),
            "horizon_end": date(2017, 9, 4),
        }
    )
    return MemoryStore(
        {
            "calendar_events": pd.DataFrame(),
            "products": pd.DataFrame(
                {"product_id": ["hotel-a", "hotel-b"], "destination_id": ["algarve", "lisbon"]}
            ),
            "destinations": pd.DataFrame(
                {"destination_id": ["algarve", "lisbon"], "region": ["middle_east"] * 2}
            ),
            "bookings": bookings,
        },
        config,
    )


def test_peak_windows_use_prior_year_and_destination_scope(historical: MemoryStore) -> None:
    seasons = supported_seasons(historical)
    assert len(seasons) == 4
    assert all(isinstance(value, SeasonSpec) for value in seasons)
    assert [
        (s.value, s.start.isoformat(), s.end.isoformat(), s.destination_ids) for s in seasons
    ] == [
        ("peak-algarve-2016", "2016-08-15", "2016-09-05", ("algarve",)),
        ("peak-lisbon-2016", "2016-08-15", "2016-09-05", ("lisbon",)),
        ("peak-algarve-2017", "2017-06-05", "2017-06-26", ("algarve",)),
        ("peak-lisbon-2017", "2017-06-05", "2017-06-26", ("lisbon",)),
    ]
    for window in resolve_seasons(historical, seasons):
        assert len(window.weeks) == 4
        assert window.weeks[0] - pd.Timedelta(weeks=52) >= pd.Timestamp(
            historical.config.history_start
        )
        assert window.decision_date == window.weeks[0] - pd.Timedelta(weeks=12)


def test_peak_selection_ignores_target_year_units_and_row_order(historical: MemoryStore) -> None:
    original = supported_seasons(historical)
    frame = historical.frames["bookings"]
    frame.loc[frame["stay_week"].dt.year.eq(2017), "units"] *= 1000
    historical.frames["bookings"] = frame.iloc[::-1].reset_index(drop=True)
    assert supported_seasons(historical) == original


def test_peak_ties_missing_history_and_incomplete_last_week(historical: MemoryStore) -> None:
    historical.frames["bookings"]["units"] = 10
    seasons = supported_seasons(historical)
    assert seasons[0].start == date(2016, 7, 4)
    assert seasons[2].start == date(2017, 1, 2)
    frame = historical.frames["bookings"]
    historical.frames["bookings"] = frame.loc[frame["stay_week"].dt.year.ne(2015)]
    assert all(value.start.year == 2017 for value in supported_seasons(historical))
    unfinished = parse_season("partial:2017-08-28:2017-08-28")
    with pytest.raises(ValueError, match="partial"):
        resolve_seasons(historical, (unfinished,))


def test_calendar_takes_precedence_and_keeps_event_scope(historical: MemoryStore) -> None:
    historical.frames["calendar_events"] = pd.DataFrame(
        {
            "event_id": ["summer-local", "too-early", "regional"],
            "start_date": pd.to_datetime(["2016-08-17", "2015-08-17", "2017-06-06"]),
            "end_date": pd.to_datetime(["2016-08-28", "2015-08-30", "2017-06-11"]),
            "scope": ["destination", "all", "region"],
            "scope_value": ["lisbon", None, "middle_east"],
        }
    )
    seasons = supported_seasons(historical)
    assert [s.value for s in seasons] == ["calendar-summer-local", "calendar-regional"]
    assert seasons[0].destination_ids == ("lisbon",)
    assert seasons[0].start == date(2016, 8, 15)
    assert seasons[0].end == date(2016, 8, 22)
    assert seasons[1].destination_ids == ("algarve", "lisbon")


@pytest.mark.parametrize(
    "text",
    [
        "missing-dates",
        "bad:2016-08-15:not-a-date",
        "bad:2016-08-16:2016-08-22",
        "bad:2016-08-22:2016-08-15",
        "../bad:2016-08-15:2016-08-22",
        "summer_2026:2026-05-04:2026-05-11",
    ],
)
def test_explicit_season_validation(text: str) -> None:
    with pytest.raises(ValueError, match=r"season|Season"):
        parse_season(text)


def test_explicit_request_records_bounds_and_rejects_duplicate_names(
    historical: MemoryStore,
) -> None:
    first = parse_season("summer-hotel:2016-08-15:2016-09-05")
    request = BacktestRequest(budget=1000, seed=7, seasons=(first,))
    assert request.to_dict()["season_windows"] == [first.to_dict()]
    assert resolve_seasons(historical, request.seasons)[0].weeks[0] == pd.Timestamp(first.start)
    with pytest.raises(ValueError, match="unique"):
        BacktestRequest(
            budget=1000, seed=7, seasons=(first, parse_season("summer-hotel:2017-06-05:2017-06-26"))
        )
    with pytest.raises(ValueError, match="Unknown season destination"):
        resolve_seasons(historical, (SeasonSpec("unknown", first.start, first.end, ("missing",)),))


@pytest.mark.parametrize(
    ("preset", "expected"),
    [
        ("tiny", (SeasonId.SUMMER_2026,)),
        (
            "small",
            (
                SeasonId.SUMMER_2025,
                SeasonId.DIWALI_2025,
                SeasonId.CHRISTMAS_2025,
                SeasonId.SUMMER_2026,
            ),
        ),
    ],
)
def test_presets_keep_exact_legacy_windows(preset: str, expected: tuple[SeasonId, ...]) -> None:
    config = load_preset(preset)
    calendar = build_catalog(config).calendar_events
    store = MemoryStore({"calendar_events": calendar}, config, imported=False)
    assert supported_seasons(store) == expected
    assert resolve_seasons(store, expected) == tuple(
        season_window(value, calendar) for value in expected
    )
    assert "season_windows" not in BacktestRequest(budget=1000, seed=7, seasons=expected).to_dict()


def test_cli_repeats_explicit_windows_without_generating_a_preset(
    historical: MemoryStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from optivoyage import backtest
    from optivoyage.data import store as store_module

    requests: list[BacktestRequest] = []

    def run(store: DatasetStore, request: BacktestRequest, **kwargs: object) -> BacktestReport:
        assert store is historical
        requests.append(request)
        from datetime import UTC, datetime

        return BacktestReport(request, (), (), datetime(2017, 8, 27, tzinfo=UTC))

    monkeypatch.setattr(store_module.DatasetStore, "open", lambda *args: historical)
    monkeypatch.setattr(backtest, "run_backtest", run)
    output = tmp_path / "report.json"
    result = CliRunner().invoke(
        app,
        [
            "backtest",
            "strategies",
            "--dataset",
            "hotels-public",
            "--season",
            "first:2016-08-15:2016-09-05",
            "--season",
            "second:2017-06-05:2017-06-26",
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    assert [s.value for s in requests[0].seasons] == ["first", "second"]
    assert requests[0].strategies == tuple(StrategyId)
    assert output.is_file()
    rejected = CliRunner().invoke(
        app, ["backtest", "strategies", "--dataset", "hotels-public", "--preset", "tiny"]
    )
    assert rejected.exit_code != 0
    assert "Use only one" in rejected.output
