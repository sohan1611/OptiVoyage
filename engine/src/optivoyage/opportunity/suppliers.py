"""Supplier comparisons from visible catalog and allotment quotes."""

from collections.abc import Iterable

import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.optimize.economics import latest_market_quotes, latest_offer_quotes


def _range(values: pd.Series, *, dates: bool = False) -> dict[str, object] | None:
    if values.empty:
        return None
    if dates:
        return {"min": pd.Timestamp(values.min()).date(), "max": pd.Timestamp(values.max()).date()}
    return {"min": values.min(), "max": values.max()}


def supplier_scorecards(
    store: DatasetStore,
    suppliers: pd.DataFrame,
    products: pd.DataFrame,
    *,
    destination_id: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    """Summarize the latest open offers in INR and native hotel/flight inventory units.

    Filters select both catalog products and their offers. Missing market quotes
    exclude offers only from the discount statistic. The public contracts contain
    no supplier order or fulfillment outcomes from which to estimate reliability.
    """
    matching = products
    if destination_id is not None:
        matching = matching.loc[matching["destination_id"] == destination_id]
    if kind is not None:
        matching = matching.loc[matching["kind"] == kind]
    if destination_id is not None or kind is not None:
        suppliers = suppliers.loc[suppliers["supplier_id"].isin(matching["supplier_id"])]

    offers = latest_offer_quotes(store)
    offers = offers.loc[
        (offers["buy_by"] >= week_start(store.config.as_of)) & (offers["available_units"] > 0)
    ].merge(
        matching[["product_id", "supplier_id", "kind"]], on="product_id", validate="many_to_one"
    )
    quotes = latest_market_quotes(store)
    offers = offers.merge(
        quotes[["product_id", "travel_week", "market_rate"]],
        on=["product_id", "travel_week"],
        how="left",
        validate="one_to_one",
    )
    offers["discount"] = 1 - offers["unit_cost"] / offers["market_rate"]
    offers["lead"] = (offers["travel_week"] - offers["offer_week"]).dt.days // 7

    result: list[dict[str, object]] = []
    for supplier in suppliers.sort_values("supplier_id").itertuples(index=False):
        catalog = matching.loc[matching["supplier_id"] == supplier.supplier_id]
        group = offers.loc[offers["supplier_id"] == supplier.supplier_id]
        discounts = group["discount"].dropna()
        kinds = sorted(set(catalog["kind"]))
        availability = group.groupby("kind")["available_units"].sum()
        result.append(
            {
                "supplier_id": str(supplier.supplier_id),
                "name": str(supplier.name),
                "as_of": store.config.as_of,
                "destination_ids": sorted(set(catalog["destination_id"])),
                "kinds": kinds,
                "product_count": len(catalog),
                "open_offer_count": len(group),
                "median_discount": float(discounts.median()) if not discounts.empty else None,
                "discount_reason": "No open offers have a visible market quote."
                if discounts.empty
                else None,
                "lot_size_range": _range(group["block_size"]),
                "minimum_order_range": _range(group["min_units"]),
                "typical_offer_lead_weeks": float(group["lead"].median())
                if not group.empty
                else None,
                "offer_expiry_range": _range(group["buy_by"], dates=True),
                "available_units": {key: int(availability.get(key, 0)) for key in kinds},
                "offer_statistics_reason": "No open offers for this selection."
                if group.empty
                else None,
                "observed_fill_rate": None,
                "observed_reliability": None,
                "reliability_reason": "The dataset contains no observed supplier orders and fulfillment outcomes.",
                "payment_terms": str(supplier.payment_terms),
                "release_days_range": _range(group["release_days"]),
                "refund_share_range": _range(group["refund_share"]),
                "not_modeled": [
                    "payment_schedule",
                    "supplier_cancellation",
                    "additional_release_terms",
                ],
            }
        )
    return result


def supplier_plan_exposure(
    lines: Iterable[tuple[str, float]], total_spend: float
) -> dict[str, tuple[int, float | None]]:
    """Return line count and fraction of full plan spend by supplier; zero spend is undefined."""
    spend: dict[str, float] = {}
    counts: dict[str, int] = {}
    for supplier_id, amount in lines:
        spend[supplier_id] = spend.get(supplier_id, 0.0) + amount
        counts[supplier_id] = counts.get(supplier_id, 0) + 1
    return {
        identifier: (count, spend[identifier] / total_spend if total_spend > 0 else None)
        for identifier, count in counts.items()
    }
