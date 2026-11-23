"""Small persisted twins and explicitly constructed weekly operations markets."""

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from optivoyage.data.store import DatasetStore, write_dataset
from optivoyage.pipeline.planning import PlanLine, PlanningContext, PlanParameters
from optivoyage.twin.simulator import TwinOutput

START = date(2026, 11, 23)
TRAVEL = date(2026, 12, 14)


@pytest.fixture(scope="module")
def ops_store(tmp_path_factory: pytest.TempPathFactory, tiny_twin: TwinOutput) -> DatasetStore:
    root = tmp_path_factory.mktemp("operations")
    write_dataset(tiny_twin, root)
    return DatasetStore.open(root, "tiny")


@pytest.fixture(scope="module")
def ops_plan(ops_store: DatasetStore) -> tuple[PlanLine, ...]:
    context = PlanningContext.build(ops_store, forecaster="baseline")
    return context.make_plan(PlanParameters(5_000_000)).lines


@pytest.fixture(scope="module")
def constructed(
    tmp_path_factory: pytest.TempPathFactory,
    tiny_twin: TwinOutput,
) -> tuple[DatasetStore, tuple[PlanLine, ...]]:
    products = tiny_twin.catalog.products.iloc[:2]
    observed = {name: frame.iloc[:0].copy() for name, frame in tiny_twin.observed.items()}
    hidden = {name: frame.copy() for name, frame in tiny_twin.hidden.items()}
    hidden["product_params"].loc[
        hidden["product_params"]["product_id"].isin(products["product_id"]),
        ["conv_ref", "price_elasticity"],
    ] = [0.05, -4.0]
    for name in ("bookings", "cancellations", "rate_quotes", "allotment_offers"):
        hidden[f"future_{name}"] = hidden[f"future_{name}"].iloc[:0].copy()
    history, searches, quotes, offers, bookings, cancels, future_quotes, future_offers = (
        [] for _ in range(8)
    )
    lines = []
    for index, row in enumerate(products.itertuples(index=False)):
        product_id = str(row.product_id)
        for offset in range(8):
            stay = pd.Timestamp("2026-08-03") + pd.Timedelta(weeks=offset)
            for lead in range(5):
                event = stay - pd.Timedelta(weeks=lead)
                history.append(
                    {
                        "product_id": product_id,
                        "stay_week": stay,
                        "booking_week": event,
                        "units": 20,
                        "avg_price": 100.0,
                    }
                )
                searches.append(
                    {
                        "product_id": product_id,
                        "stay_week": stay,
                        "search_week": event,
                        "searches": 400,
                        "sold_out_searches": 0,
                    }
                )
                quotes.append(
                    {
                        "product_id": product_id,
                        "stay_week": stay,
                        "quote_week": event,
                        "market_rate": 100.0,
                    }
                )
        offers.append(
            {
                "offer_id": f"initial-{index}",
                "product_id": product_id,
                "travel_week": pd.Timestamp(TRAVEL),
                "offer_week": pd.Timestamp("2026-11-16"),
                "unit_cost": 50.0,
                "block_size": 5,
                "min_units": 0,
                "available_units": 300,
                "release_days": 14,
                "refund_share": 0.5,
            }
        )
        quotes.append(
            {
                "product_id": product_id,
                "stay_week": pd.Timestamp(TRAVEL),
                "quote_week": pd.Timestamp("2026-11-16"),
                "market_rate": 100.0,
            }
        )
        for week, units, cancelled in zip(
            (START + timedelta(weeks=i) for i in range(4)),
            (0, 10, 5, 0) if index == 0 else (100, 10, 0, 0),
            (0, 3, 0, 0) if index == 0 else (0, 8, 0, 0),
            strict=True,
        ):
            bookings.append(
                {
                    "product_id": product_id,
                    "stay_week": pd.Timestamp(TRAVEL),
                    "booking_week": pd.Timestamp(week),
                    "units": units,
                    "avg_price": 100.0,
                }
            )
            if cancelled:
                cancels.append(
                    {
                        "product_id": product_id,
                        "stay_week": pd.Timestamp(TRAVEL),
                        "cancel_week": pd.Timestamp(week),
                        "units": cancelled,
                    }
                )
            future_quotes.append(
                {
                    "product_id": product_id,
                    "stay_week": pd.Timestamp(TRAVEL),
                    "quote_week": pd.Timestamp(week),
                    "market_rate": 100.0,
                }
            )
        future_offers.append(
            {
                **offers[-1],
                "offer_id": f"new-{index}",
                "offer_week": pd.Timestamp(START),
                "unit_cost": 60.0,
                "available_units": 30,
                "release_days": 7,
                "refund_share": 0.75,
            }
        )
        quantity = 100 if index == 0 else 20
        lines.append(
            PlanLine(
                line_id=f"line-{index}",
                product_id=product_id,
                product_name=str(row.name),
                kind=str(row.kind),
                destination_id=str(row.destination_id),
                destination_name="Destination",
                supplier_id=str(row.supplier_id),
                supplier_name="Supplier",
                travel_week=TRAVEL,
                offer_id=f"initial-{index}",
                buy_by=START,
                quantity=quantity,
                lot_size=5,
                unit_cost=50.0,
                selling_price=100.0,
                salvage_value=10.0,
                spend=quantity * 50.0,
                demand_p10=80.0,
                demand_p50=80.0,
                demand_p90=80.0,
                expected_sales=float(quantity),
                expected_profit=quantity * 50.0,
                sell_through_probability=1.0,
                critical_ratio=0.5,
                reasons=(),
            )
        )
    for name, rows in (
        ("bookings", history),
        ("searches", searches),
        ("rate_quotes", quotes),
        ("allotment_offers", offers),
    ):
        observed[name] = pd.DataFrame(rows)
    for name, rows in (
        ("bookings", bookings),
        ("cancellations", cancels),
        ("rate_quotes", future_quotes),
        ("allotment_offers", future_offers),
    ):
        hidden[f"future_{name}"] = pd.DataFrame(rows)
    output = replace(tiny_twin, observed=observed, hidden=hidden)
    root: Path = tmp_path_factory.mktemp("operations-controlled")
    write_dataset(output, root)
    return DatasetStore.open(root, "tiny"), tuple(lines)
