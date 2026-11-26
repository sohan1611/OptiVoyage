"""Hotel booking and procurement timing remain independent of flight timing."""

import numpy as np
import pandas as pd
import pytest

from optivoyage.config import DynamicsConfig, SimulationConfig
from optivoyage.domain.enums import ProductKind
from optivoyage.domain.time import week_start
from optivoyage.twin import TwinOutput, simulate
from optivoyage.twin.hotel_leads import HOTEL_LEAD_BIN_EDGES, HOTEL_LEAD_COUNTS


def _empirical(config: SimulationConfig, schedule: tuple[int, ...] | None = None) -> TwinOutput:
    dynamics = DynamicsConfig.model_validate(
        config.dynamics.model_dump()
        | {"hotel_lead_profile": "empirical", "hotel_offer_leads": schedule}
    )
    return simulate(config.model_copy(update={"dynamics": dynamics}))


def test_empirical_bookings_match_gross_source_bins(tiny_twin: TwinOutput) -> None:
    # Add a domestic city to cover all four profiles and keep this sample below capacity.
    output = _empirical(
        tiny_twin.config.model_copy(
            update={"destinations": ["goa", "bangkok", "mumbai"], "demand_scale": 0.45}
        )
    )
    products = output.catalog.products.merge(output.catalog.destinations, on="destination_id")
    hotels = products.loc[products["kind"].eq(ProductKind.HOTEL_ROOM)]
    bookings = output.observed["bookings"].merge(
        hotels[["product_id", "dest_type", "is_international"]],
        on="product_id",
        validate="many_to_one",
    )
    bookings = bookings.loc[bookings["stay_week"].lt(week_start(output.config.as_of))].copy()
    bookings["city"] = bookings["dest_type"].eq("city") & ~bookings["is_international"]
    bookings["summer"] = bookings["stay_week"].dt.quarter.isin([2, 3])
    bookings["lead"] = (bookings["stay_week"] - bookings["booking_week"]).dt.days // 7
    assert bookings["lead"].max() == 52
    groups = bookings.groupby(["city", "summer"], observed=True)
    assert groups.ngroups == 4
    for (city, summer), group in groups:
        counts, _ = np.histogram(group["lead"], bins=HOTEL_LEAD_BIN_EDGES, weights=group["units"])
        target = np.asarray(HOTEL_LEAD_COUNTS[2 * int(city) + int(summer)])
        # Sampling, conversion and capacity constrain the realized gross bookings.
        assert counts / counts.sum() == pytest.approx(target / target.sum(), abs=0.025)


def test_custom_offer_schedule_changes_only_hotel_offers(tiny_twin: TwinOutput) -> None:
    standard = _empirical(tiny_twin.config)
    extended = _empirical(tiny_twin.config, tuple(range(26, 0, -2)))
    products = tiny_twin.catalog.products
    flights = products.loc[products["kind"].eq(ProductKind.FLIGHT_BLOCK), "product_id"]
    for group in ("observed", "hidden"):
        baseline = getattr(tiny_twin, group)
        a, b = getattr(standard, group), getattr(extended, group)
        for name, frame in baseline.items():
            if "product_id" not in frame:
                continue
            expected = frame.loc[frame["product_id"].isin(flights)].reset_index(drop=True)
            for candidate in (a, b):
                actual = candidate[name].loc[candidate[name]["product_id"].isin(flights)]
                pd.testing.assert_frame_equal(
                    actual.reset_index(drop=True), expected, check_exact=True
                )
            if not name.endswith("allotment_offers"):
                pd.testing.assert_frame_equal(a[name], b[name], check_exact=True)

    new_offers = extended.observed["allotment_offers"]
    hotels = new_offers.loc[~new_offers["product_id"].isin(flights)]
    lead = (hotels["travel_week"] - hotels["offer_week"]).dt.days // 7
    assert set(lead) == set(range(26, 0, -2))
    old_offers = standard.observed["allotment_offers"]
    common = hotels.merge(old_offers[["offer_id", "available_units"]], on="offer_id")
    assert (common["available_units_x"] == common["available_units_y"]).all()
