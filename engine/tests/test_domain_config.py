from dataclasses import FrozenInstanceError
from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from optivoyage.config import SimulationConfig, config_hash, load_preset
from optivoyage.domain.models import Destination
from optivoyage.domain.time import week_start, weeks_between
from optivoyage.twin.catalog import DESTINATIONS


@pytest.mark.parametrize(
    ("preset", "destinations", "hotels", "rooms", "routes", "history"),
    [
        ("tiny", 5, 2, 1, 1, date(2025, 1, 6)),
        ("small", 12, 4, 2, 2, date(2024, 1, 1)),
        ("full", 36, 6, 2, 3, date(2023, 1, 2)),
    ],
)
def test_presets(
    preset: str,
    destinations: int,
    hotels: int,
    rooms: int,
    routes: int,
    history: date,
) -> None:
    config = load_preset(preset)
    assert config.name == preset
    assert config.seed == 7
    assert config.as_of == date(2026, 11, 20)
    assert config.horizon_end == date(2027, 3, 29)
    assert config.history_start == history
    assert (
        len(DESTINATIONS) if config.destinations == "all" else len(config.destinations)
    ) == destinations
    assert config.hotels_per_destination == hotels
    assert len(config.room_types) == rooms
    assert config.max_routes_per_destination == routes
    assert config.dynamics.cancellation_base_rate == 0.15


def test_hash_stable_and_sensitive() -> None:
    config = load_preset("tiny")
    payload = config.model_dump(mode="json")
    reordered = dict(reversed(list(payload.items())))
    assert config_hash(config) == config_hash(SimulationConfig.model_validate(reordered))
    assert len(config_hash(config)) == 12
    assert set(config_hash(config)) <= set("0123456789abcdef")
    for key, value in (("seed", 8), ("name", "other"), ("demand_scale", 2.0)):
        assert config_hash(config) != config_hash(
            SimulationConfig.model_validate(payload | {key: value})
        )
    payload["dynamics"]["shock_rate_per_year"] = 2.0
    assert config_hash(config) != config_hash(SimulationConfig.model_validate(payload))


@pytest.mark.parametrize(
    "change",
    [
        {"history_start": "2026-11-20"},
        {"as_of": "2027-03-29"},
        {"destinations": ["atlantis"]},
        {"room_types": []},
        {"hotels_per_destination": 13},
        {"max_routes_per_destination": 7},
        {"destinations": ["goa", "goa"]},
        {"room_types": ["standard", "standard"]},
        {"hubs": ["XXX"]},
        {"unknown_field": 1},
        {"dynamics": {"allotment_discount_range": [0.3, 0.1]}},
    ],
)
def test_invalid_config(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SimulationConfig.model_validate(load_preset("tiny").model_dump() | change)


def test_frozen_config_and_records() -> None:
    config = load_preset("tiny")
    with pytest.raises(ValidationError):
        config.seed = 8
    with pytest.raises(ValidationError):
        config.dynamics.shock_rate_per_year = 0.0
    destination: Destination = DESTINATIONS[0]
    with pytest.raises(FrozenInstanceError):
        destination.name = "Changed"


def test_unknown_preset() -> None:
    with pytest.raises(ValueError, match="Unknown preset"):
        load_preset("../tiny")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-11-20 18:30", "2026-11-16"),
        ("2023-01-01", "2022-12-26"),
        ("2024-01-01", "2024-01-01"),
        ("2026-11-22T10:00:00+05:30", "2026-11-16"),
    ],
)
def test_week_start(value: str, expected: str) -> None:
    assert week_start(value) == pd.Timestamp(expected)
    assert week_start(value).tzinfo is None


def test_weeks_between() -> None:
    weeks = weeks_between(date(2026, 11, 20), date(2026, 12, 1))
    assert weeks.equals(pd.date_range("2026-11-16", "2026-11-30", freq="W-MON"))
    assert str(weeks.dtype) == "datetime64[ns]"
    assert weeks_between("2026-12-01", "2026-11-20").empty
    with pytest.raises(ValueError, match="non-missing"):
        week_start(pd.NaT)
