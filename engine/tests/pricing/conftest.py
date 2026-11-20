"""Observed tiny dataset and deterministic single-product pricing inputs."""

from datetime import date
from pathlib import Path

import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.pricing.curve import PricingInputs
from optivoyage.pricing.response import PriceResponse
from optivoyage.twin.simulator import TwinOutput


@pytest.fixture(scope="module")
def pricing_store(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> DatasetStore:
    root: Path = tmp_path_factory.mktemp("pricing")
    write_dataset(tiny_twin, root)
    return DatasetStore.open(root, "tiny")


@pytest.fixture
def inputs() -> PricingInputs:
    return PricingInputs(
        product_id="test-room",
        travel_week=date(2027, 1, 4),
        market_rate=1_000.0,
        current_price=1_060.0,
        unit_cost=650.0,
        salvage_value=300.0,
        quantiles=(5.0, 10.0, 20.0, 45.0, 60.0, 85.0, 100.0),
        response=PriceResponse(a=-3.0, b=-5.0, market_rate=1_000.0),
        lot_size=5,
        available_units=200,
    )
