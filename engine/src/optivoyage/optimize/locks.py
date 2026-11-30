"""Whole-lot lower bounds and their upfront feasibility checks."""

from collections.abc import Mapping

import numpy as np
import pandas as pd

from optivoyage.optimize._portfolio import IntArray


def locked_minimums(items: pd.DataFrame, quantities: Mapping[str, int] | None) -> IntArray | None:
    """Return item-ordered unit floors validated against the whole-lot activation minimum."""
    if not quantities:
        return None
    offers = items["offer_id"]
    unknown = set(quantities) - set(offers)
    if unknown:
        raise ValueError(f"locked_quantities must identify eligible candidates: {min(unknown)}")
    required = np.zeros(len(items), dtype=np.int64)
    selected = offers.isin(quantities).to_numpy(dtype=bool)
    for index, row in zip(
        np.flatnonzero(selected), items.loc[selected].itertuples(index=False), strict=True
    ):
        units = quantities[row.offer_id]
        if type(units) is not int or units < 0 or units % row.lot_size:
            raise ValueError(
                f"locked_quantities for {row.offer_id} must be a nonnegative multiple "
                f"of its lot size ({row.lot_size})"
            )
        activation = (row.min_units + row.lot_size - 1) // row.lot_size * row.lot_size
        if 0 < units < activation:
            raise ValueError(
                f"locked_quantities for {row.offer_id} is below the offer's minimum order "
                f"of {activation} units"
            )
        if units > row.available_units:
            raise ValueError(f"locked_quantities for {row.offer_id} exceeds available units")
        required[index] = units
    return required if required.any() else None


def validate_locked_spend(
    items: pd.DataFrame,
    required: IntArray | None,
    budget: float,
    destination_share: float,
    supplier_share: float,
) -> None:
    """Reject locked INR spend exceeding the budget or either absolute group cap."""
    if required is None:
        return
    spend = items["unit_cost"] * required
    if float(spend.sum()) > budget:
        raise ValueError("locked_quantities exceeds the budget")
    for dimension, share in (("destination", destination_share), ("supplier", supplier_share)):
        groups = spend.groupby(items[f"{dimension}_id"]).sum()
        over = groups[groups > budget * share]
        if not over.empty:
            raise ValueError(f"locked_quantities exceeds max_{dimension}_share for {over.index[0]}")
