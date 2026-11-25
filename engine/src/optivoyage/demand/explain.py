"""Human-readable first-order approximations to median demand tree contributions."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

if TYPE_CHECKING:
    from optivoyage.demand.lgbm import LightGBMQuantileForecaster

FEATURE_LABELS = {
    "cal_event_intensity": "Calendar events",
    "cal_long_weekend": "Long weekend",
    "cal_school_vacation": "School vacation",
    "cal_week_sin": "Time of year",
    "cal_week_cos": "Time of year",
    "cal_month": "Travel month",
    "pace_on_hand": "Bookings on hand",
    "pace_bookings_last_2w": "Recent booking pace",
    "pace_on_hand_ratio_last_year": "Booking pace versus last year",
    "hist_same_week_last_year": "Same week last year",
    "hist_same_week_ly": "Same week last year",
    "hist_same_lead_last_year": "Bookings at this lead last year",
    "hist_trailing_4w_mean": "Recent four-week demand",
    "hist_trailing_8w_mean": "Recent eight-week demand",
    "hist_trailing_12w_mean": "Recent twelve-week demand",
    "hist_yoy_trailing_8w_ratio": "Year-on-year demand growth",
    "intent_searches_to_date": "Search interest",
    "intent_look_to_book": "Search conversion",
    "intent_sold_out_searches_to_date": "Sold-out searches",
    "intent_sold_out_to_date": "Recent sellout",
    "trend_index": "Destination interest",
    "trend_change_4w": "Change in destination interest",
    "price_market_rate_ratio": "Market price",
    "price_fx_ratio": "Exchange rate",
    "price_open_offer": "Available supplier offer",
    "price_offer_discount": "Supplier discount",
    "attr_kind": "Product type",
    "attr_destination_id": "Destination",
    "attr_region": "Region",
    "attr_dest_type": "Destination type",
    "attr_room_type": "Room type",
    "attr_star_band": "Hotel star band",
    "attr_is_international": "International travel",
    "attr_capacity": "Product capacity",
    "attr_base_rate": "Base price",
    "season_yhat": "Destination seasonal demand",
    "season_ratio": "Destination season",
    "decision_lead": "Weeks before travel",
}


@dataclass(frozen=True, slots=True)
class DemandDriver:
    """A signed approximate change in demand units for one labelled feature."""

    feature: str
    label: str
    contribution: float


def tree_explainer(model: "LightGBMQuantileForecaster") -> Any:
    """Build the SHAP TreeExplainer for the q50 model; callers serving many requests cache it."""
    if "q50" not in model.models:
        raise ValueError("Fit the median quantile model before requesting explanations")
    import shap

    return shap.TreeExplainer(model.models["q50"])


def explain_predictions(
    model: "LightGBMQuantileForecaster", frame: pd.DataFrame, *, explainer: Any | None = None
) -> pd.DataFrame:
    """Return five drivers per row using TreeExplainer on the log1p q50 tree model.

    Each log-space SHAP value is multiplied by the predicted original-scale q50
    as a first-order approximation in demand units. These local approximations
    do not add exactly to predicted demand and exclude conformal interval corrections.
    """
    if "q50" not in model.models:
        raise ValueError("Fit the median quantile model before requesting explanations")
    matrix = model.feature_matrix(frame)
    predicted = model.predict(frame)
    result = predicted[["product_id", "stay_week", "decision_lead"]].copy()
    if frame.empty:
        result["drivers"] = pd.Series(dtype=object)
        return result
    tree = explainer if explainer is not None else tree_explainer(model)
    values = np.asarray(tree.shap_values(matrix), dtype=np.float64)
    top = np.argsort(-np.abs(values), axis=1, kind="stable")[:, :5]
    median = predicted["q50"].to_numpy(float)
    result["drivers"] = [
        tuple(
            DemandDriver(
                model.feature_columns[int(column)],
                FEATURE_LABELS.get(
                    model.feature_columns[int(column)],
                    model.feature_columns[int(column)].replace("_", " ").capitalize(),
                ),
                float(values[row, column] * median[row]),
            )
            for column in columns
        )
        for row, columns in enumerate(top)
    ]
    return result
