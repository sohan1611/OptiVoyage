"""As-of supplier offers and explicit pricing and recovery assumptions."""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start
from optivoyage.optimize.sale_price import DEFAULT_SALE_PRICE_CALIBRATION, calibrate_sale_prices

OFFER_VALIDITY = pd.Timedelta(weeks=1)


@dataclass(frozen=True, slots=True)
class EconomicsConfig:
    """Sell at 6% above market; recover 85% of best refund/resale, capped below cost.

    Resale is assumed to recover half the selling price. Offers have a seven-day
    buying deadline; the candidate universe retains the latest open quote per
    future item, independently of supplier release terms.
    """

    markup_on_market: float = 1.06
    salvage_efficiency: float = 0.85
    resale_share_of_price: float = 0.5


def latest_offer_quotes(store: DatasetStore) -> pd.DataFrame:
    """Return one visible supplier quote per future product/week, including its expiry Monday."""
    as_of = week_start(store.config.as_of)
    offers = store.table("allotment_offers")
    offers = offers.loc[(offers["offer_week"] <= as_of) & (as_of < offers["travel_week"])]
    offers = offers.sort_values(["offer_week", "offer_id"]).drop_duplicates(
        ["product_id", "travel_week"], keep="last"
    )
    return offers.assign(buy_by=offers["offer_week"] + OFFER_VALIDITY)


def open_offers(offers: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """Return quote rows whose buy-by date is on or after the Monday containing as_of."""
    return offers.loc[offers["buy_by"] >= week_start(as_of)]


def latest_market_quotes(store: DatasetStore) -> pd.DataFrame:
    """Return latest visible market quotes and their event Mondays for each product/week."""
    quotes = store.table("rate_quotes")
    quotes = quotes.loc[quotes["quote_week"] <= week_start(store.config.as_of)]
    return (
        quotes.sort_values("quote_week")
        .drop_duplicates(["product_id", "stay_week"], keep="last")
        .rename(columns={"stay_week": "travel_week"})
    )


def build_economics(
    store: DatasetStore,
    config: EconomicsConfig = EconomicsConfig(),
    *,
    sale_price_calibration: bool = DEFAULT_SALE_PRICE_CALIBRATION,
    include_decision_week: bool = True,
) -> pd.DataFrame:
    """Return open future-item offers with INR prices, lot bounds and buy dates."""
    offers = open_offers(latest_offer_quotes(store), store.config.as_of)
    products = (
        store.table("products").drop(columns="min_units").rename(columns={"name": "product_name"})
    )
    destinations = store.table("destinations")[["destination_id", "name"]].rename(
        columns={"name": "destination_name"}
    )
    suppliers = store.table("suppliers")[["supplier_id", "name"]].rename(
        columns={"name": "supplier_name"}
    )
    quotes = latest_market_quotes(store)
    items = (
        offers.merge(products, on="product_id", validate="many_to_one")
        .merge(destinations, on="destination_id", validate="many_to_one")
        .merge(suppliers, on="supplier_id", validate="many_to_one")
        .merge(
            quotes[["product_id", "travel_week", "market_rate", "quote_week"]],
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
    items["item_id"] = items["product_id"] + "-" + items["travel_week"].dt.strftime("%Y%m%d")
    if sale_price_calibration:
        items = calibrate_sale_prices(
            store,
            items,
            markup_on_market=config.markup_on_market,
            include_decision_week=include_decision_week,
        )
    return items.sort_values("item_id").reset_index(drop=True)
