"""As-of supplier offers and explicit pricing and recovery assumptions."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION, calibrate_sale_prices


@dataclass(frozen=True, slots=True)
class EconomicsConfig:
    """Sell at 6% above market; recover 85% of best refund/resale, capped below cost.

    Resale is assumed to recover half the selling price. Offers have a seven-day
    buying deadline; the candidate universe retains the latest observed offer
    per future item, independently of supplier release terms.
    """

    markup_on_market: float = 1.06
    salvage_efficiency: float = 0.85
    resale_share_of_price: float = 0.5


def build_economics(
    store: DatasetStore,
    config: EconomicsConfig = EconomicsConfig(),
    *,
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION,
    include_decision_week: bool = True,
) -> pd.DataFrame:
    """Return latest observed future-item offers with INR prices, lot bounds and buy dates."""
    as_of = week_start(store.config.as_of)
    offers = store.table("allotment_offers")
    offers = offers.loc[(offers["offer_week"] <= as_of) & (as_of < offers["travel_week"])]
    offers = offers.sort_values(["offer_week", "offer_id"]).drop_duplicates(
        ["product_id", "travel_week"], keep="last"
    )
    products = (
        store.table("products").drop(columns="min_units").rename(columns={"name": "product_name"})
    )
    destinations = store.table("destinations")[["destination_id", "name"]].rename(
        columns={"name": "destination_name"}
    )
    suppliers = store.table("suppliers")[["supplier_id", "name"]].rename(
        columns={"name": "supplier_name"}
    )
    quotes = store.table("rate_quotes")
    quotes = quotes.loc[quotes["quote_week"] <= as_of].sort_values("quote_week")
    quotes = quotes.drop_duplicates(["product_id", "stay_week"], keep="last").rename(
        columns={"stay_week": "travel_week"}
    )
    items = (
        offers.merge(products, on="product_id", validate="many_to_one")
        .merge(destinations, on="destination_id", validate="many_to_one")
        .merge(suppliers, on="supplier_id", validate="many_to_one")
        .merge(
            quotes[["product_id", "travel_week", "market_rate"]],
            on=["product_id", "travel_week"],
            validate="one_to_one",
        )
    )
    items["selling_price"] = items["market_rate"] * config.markup_on_market
    items["salvage_value"] = np.minimum(
        0.95 * items["unit_cost"],
        config.salvage_efficiency
        * np.maximum(
            items["refund_share"] * items["unit_cost"],
            config.resale_share_of_price * items["selling_price"],
        ),
    )
    items["buy_by"] = items["offer_week"] + pd.Timedelta(days=7)
    items["item_id"] = items["product_id"] + "-" + items["travel_week"].dt.strftime("%Y%m%d")
    if sale_price_calibration:
        items = calibrate_sale_prices(
            store,
            items,
            markup_on_market=config.markup_on_market,
            include_decision_week=include_decision_week,
        )
    return items.sort_values("item_id").reset_index(drop=True)
