"""Observed-only demand reconstruction from search exposure or censored bookings."""

import logging
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from scipy.special import expit, logit
from scipy.stats import norm

from optivoyage.data.store import DatasetStore
from optivoyage.domain.time import week_start

logger = logging.getLogger(__name__)
KEYS = ["product_id", "stay_week"]
type FloatArray = NDArray[np.float64]
type Method = Literal["search", "em", "auto"]


def _shrink(local: FloatArray, pooled: FloatArray, n: FloatArray, kappa: float) -> FloatArray:
    weight = n / (n + kappa)
    return np.asarray(weight * local + (1 - weight) * pooled, dtype=np.float64)


def _cells(store: DatasetStore) -> pd.DataFrame:
    cutoff = pd.Timestamp(store.config.as_of)
    searches = store.table("searches").rename(columns={"search_week": "event_week"})
    bookings = store.table("bookings").rename(columns={"booking_week": "event_week"})
    quotes = store.table("rate_quotes").rename(columns={"quote_week": "event_week"})
    searches = searches.loc[searches["event_week"] <= cutoff]
    bookings = bookings.loc[bookings["event_week"] <= cutoff]
    quotes = quotes.loc[quotes["event_week"] <= cutoff]
    keys = [*KEYS, "event_week"]
    cells = bookings.merge(searches, on=keys, how="outer", validate="one_to_one")
    cells = cells.merge(quotes, on=keys, how="left", validate="one_to_one")
    cells[["units", "searches", "sold_out_searches"]] = cells[
        ["units", "searches", "sold_out_searches"]
    ].fillna(0.0)
    lead = (cells["stay_week"] - cells["event_week"]).dt.days // 7
    cells["bucket"] = np.searchsorted([2, 5, 9, 14], lead, side="right")
    dims = store.table("products")[["product_id", "destination_id"]].merge(
        store.table("destinations")[["destination_id", "dest_type"]],
        on="destination_id",
        validate="many_to_one",
    )
    cells = cells.merge(dims[["product_id", "dest_type"]], on="product_id", validate="many_to_one")
    # Missing booking prices can occur in sparse external logs. Use observed product
    # markup, then the pooled observed markup, with a neutral ratio as last resort.
    ratio = cells["avg_price"] / cells["market_rate"]
    valid = ratio.where(np.isfinite(ratio) & (ratio > 0))
    product_ratio = valid.groupby(cells["product_id"]).transform("median")
    fallback = float(valid.median()) if valid.notna().any() else 1.0
    cells["log_ratio"] = np.log(valid.fillna(product_ratio).fillna(fallback))
    return cells


def _price_slope(open_cells: pd.DataFrame) -> float:
    """Fit one binomial logit slope with product/bucket conversion offsets.

    Price is log(INR selling price / same-lead INR market rate). Within-group
    centering removes persistent product markup/conversion differences. The fitted
    coefficient is stored in output attrs as log_price_slope (log odds per log ratio).
    A constant-price sample cannot identify a slope and uses zero.
    """
    if open_cells.empty:
        return 0.0
    groups = open_cells.groupby(["product_id", "bucket"], observed=True)
    n = open_cells["searches"].to_numpy(dtype=np.float64)
    y = open_cells["units"].to_numpy(dtype=np.float64)
    totals = groups[["units", "searches", "price_exposure"]].transform("sum")
    center = totals["price_exposure"] / totals["searches"]
    x = (open_cells["log_ratio"] - center).to_numpy(dtype=np.float64)
    if float(np.dot(n, x * x)) < 1e-10:
        return 0.0
    codes = groups.ngroup().to_numpy(dtype=np.int64)
    group_n = np.bincount(codes, weights=n)
    group_y = np.bincount(codes, weights=y)
    offsets = logit(np.clip(group_y / group_n, 1e-9, 1 - 1e-9))
    slope = 0.0
    # Newton updates profile out nuisance product/bucket intercepts. Refitting
    # them is essential: the logit of the mean rate is not the mean logit.
    for _ in range(100):
        probability = expit(offsets[codes] + slope * x)
        residual = y - n * probability
        weight = n * probability * (1 - probability)
        score = np.bincount(codes, weights=residual)
        information = np.maximum(np.bincount(codes, weights=weight), 1e-12)
        cross = np.bincount(codes, weights=weight * x)
        curvature = float(np.dot(weight, x * x) - np.sum(cross * cross / information))
        if curvature <= 1e-12:
            return slope
        delta = (
            float(np.dot(residual, x)) - float(np.sum(cross * score / information))
        ) / curvature
        updated = float(np.clip(slope + delta, -30.0, 0.0))
        intercept_delta = np.clip((score - cross * (updated - slope)) / information, -2, 2)
        offsets += intercept_delta
        change = max(abs(updated - slope), float(np.max(np.abs(intercept_delta))))
        slope = updated
        if change < 1e-6:
            return slope
    logger.warning("Price slope fit reached 100 iterations; using its final coefficient")
    return slope


def _search_estimates(cells: pd.DataFrame, kappa: float) -> tuple[pd.DataFrame, float]:
    opened = cells.loc[(cells["sold_out_searches"] == 0) & (cells["searches"] > 0)].copy()
    opened["price_exposure"] = opened["searches"] * opened["log_ratio"]
    slope = _price_slope(opened)
    if opened.empty and (cells["sold_out_searches"] > 0).any():
        raise ValueError("Search reconstruction requires at least one open cell with searches")
    total_n = float(opened["searches"].sum())
    total_rate = float(opened["units"].sum()) / total_n if total_n else 0.0
    total_x = float(opened["price_exposure"].sum()) / total_n if total_n else 0.0
    x = cells["log_ratio"].to_numpy(dtype=np.float64)

    def adjusted(rate: FloatArray, center: FloatArray) -> FloatArray:
        # Preserve exact zero/one conversion when the data identify a boundary.
        estimate = expit(logit(np.clip(rate, 1e-12, 1 - 1e-12)) + slope * (x - center))
        return np.asarray(np.where((rate == 0) | (rate == 1), rate, estimate), dtype=np.float64)

    pooled = adjusted(np.full(len(cells), total_rate), np.full(len(cells), total_x))
    for keys in (["bucket"], ["bucket", "dest_type"], ["bucket", "product_id"]):
        stats = opened.groupby(keys, as_index=False, observed=True)[
            ["units", "searches", "price_exposure"]
        ].sum()
        matched = cells[keys].merge(stats, on=keys, how="left", validate="many_to_one")
        n = matched["searches"].fillna(0.0).to_numpy(dtype=np.float64)
        denominator = np.maximum(n, 1.0)
        rate = matched["units"].fillna(0.0).to_numpy(dtype=np.float64) / denominator
        center = matched["price_exposure"].fillna(0.0).to_numpy(dtype=np.float64) / denominator
        local = adjusted(rate, center)
        if keys == ["bucket"]:
            pooled = np.where(n > 0, local, pooled)
        else:
            pooled = _shrink(local, pooled, n, kappa)
    reconstructed = cells[KEYS].copy()
    reconstructed["lost_demand_estimate"] = cells["sold_out_searches"].to_numpy() * pooled
    lost = reconstructed.groupby(KEYS, as_index=False)["lost_demand_estimate"].sum()
    return lost, slope


def _fourier(stays: pd.Series) -> FloatArray:
    # A continuous 365.25-day calendar avoids discontinuities at ISO week 53.
    years = (stays - pd.Timestamp("2000-01-03")).dt.days.to_numpy(dtype=np.float64) / 365.25
    angle = 2 * np.pi * years[:, None] * np.arange(1, 4)[None, :]
    return np.column_stack([np.ones(len(stays)), np.sin(angle), np.cos(angle)])


def _fit_em(
    design: FloatArray,
    bookings: FloatArray,
    censored: NDArray[np.bool_],
    tolerance: float = 1e-4,
    max_iterations: int = 200,
) -> tuple[FloatArray, float, int, bool]:
    # Half a unit is a finite log-scale continuity correction for zero bookings;
    # original zero counts are retained in the public output.
    y = np.log(np.maximum(bookings, 0.5))
    if censored.all():
        raise ValueError("EM requires at least one uncensored completed item per product")
    beta = np.asarray(np.linalg.lstsq(design, y, rcond=None)[0], dtype=np.float64)
    sigma = max(float(np.std(y - design @ beta)), 0.1)
    for iteration in range(1, max_iterations + 1):
        mu = design @ beta
        a = (y - mu) / sigma
        mills = np.exp(norm.logpdf(a) - norm.logsf(a))
        expected = np.where(censored, mu + sigma * mills, y)
        second = np.where(censored, mu * mu + sigma * sigma + sigma * (mu + y) * mills, y * y)
        updated = np.asarray(np.linalg.lstsq(design, expected, rcond=None)[0], dtype=np.float64)
        fitted = design @ updated
        variance = float(np.mean(second - 2 * fitted * expected + fitted * fitted))
        next_sigma = np.sqrt(max(variance, 1e-6))
        change = max(float(np.max(np.abs(updated - beta))), abs(float(next_sigma) - sigma))
        beta, sigma = updated, float(next_sigma)
        if change < tolerance:
            return beta, sigma, iteration, True
    return beta, sigma, max_iterations, False


def _em_estimates(items: pd.DataFrame, as_of: pd.Timestamp) -> tuple[pd.Series, dict[str, int]]:
    estimates = items["observed_bookings"].astype(float).copy()
    iterations: dict[str, int] = {}
    for product, group in items.groupby("product_id", sort=True):
        completed = group.loc[group["stay_week"] <= as_of]
        if not group["censored"].any():
            iterations[str(product)] = 0
            continue
        if completed.empty:
            raise ValueError(f"EM requires completed observed items for product {product}")
        beta, sigma, count, converged = _fit_em(
            _fourier(completed["stay_week"]),
            completed["observed_bookings"].to_numpy(dtype=np.float64),
            completed["censored"].to_numpy(dtype=np.bool_),
        )
        iterations[str(product)] = count
        if not converged:
            logger.warning("EM reached 200 iterations for product %s", product)
        selected = group.loc[group["censored"]]
        mu = _fourier(selected["stay_week"]) @ beta
        bound = selected["observed_bookings"].to_numpy(dtype=np.float64)
        a = (np.log(np.maximum(bound, 0.5)) - mu) / sigma
        log_mean = mu + 0.5 * sigma * sigma + norm.logsf(a - sigma) - norm.logsf(a)
        estimates.loc[selected.index] = np.maximum(bound, np.exp(log_mean))
    return estimates, iterations


def unconstrain(
    store: DatasetStore,
    method: Method = "auto",
    *,
    kappa: float = 200.0,
) -> pd.DataFrame:
    """Return observed items' gross unconstrained demand in booking units, without hidden data.

    Search conversion is pooled by lead bucket, destination type and product with
    n/(n+kappa) search weights and a pooled log-price logistic adjustment. Output
    attrs document the fitted slope and EM iterations. Auto selects EM per product
    only when that product has no search rows. Without logs, gross bookings reaching
    public weekly capacity proxy censoring; true randomized availability is unknown.
    EM uses completed stays to fit three annual harmonics and a log-normal variance.
    Future stays represent observed demand to date, not a full-horizon forecast.
    """
    if method not in {"search", "em", "auto"}:
        raise ValueError("method must be search, em or auto")
    if not np.isfinite(kappa) or kappa <= 0:
        raise ValueError("kappa must be a finite positive search count")
    cells = _cells(store)
    items = cells.groupby(KEYS, as_index=False).agg(
        observed_bookings=("units", "sum"), censored=("sold_out_searches", "max")
    )
    items["censored"] = items["censored"] > 0
    searches = store.table("searches")
    logged = set(
        searches.loc[searches["search_week"] <= pd.Timestamp(store.config.as_of), "product_id"]
    )
    missing = ~items["product_id"].isin(logged)
    if method == "search" and missing.any():
        raise ValueError("Search logs unavailable for some products; use method='auto' or 'em'")
    capacity = items["product_id"].map(store.table("products").set_index("product_id")["capacity"])
    items.loc[missing, "censored"] = (
        items.loc[missing, "observed_bookings"] >= capacity.loc[missing]
    )
    use_em = pd.Series(method == "em", index=items.index) | (missing & (method == "auto"))
    items["method"] = np.where(use_em, "em", "search")
    items["unconstrained_demand"] = items["observed_bookings"].astype(float)
    slope = 0.0
    if (~use_em).any():
        selected_cells = cells.loc[
            cells["product_id"].isin(items.loc[~use_em, "product_id"])
        ].copy()
        lost, slope = _search_estimates(selected_cells, kappa)
        indexed = lost.set_index(KEYS)["lost_demand_estimate"]
        values = indexed.reindex(pd.MultiIndex.from_frame(items.loc[~use_em, KEYS])).to_numpy()
        items.loc[~use_em, "unconstrained_demand"] += values
    iterations: dict[str, int] = {}
    if use_em.any():
        estimates, iterations = _em_estimates(items.loc[use_em], week_start(store.config.as_of))
        items.loc[use_em, "unconstrained_demand"] = estimates
    items["lost_demand_estimate"] = items["unconstrained_demand"] - items["observed_bookings"]
    items.attrs["log_price_slope"] = slope
    items.attrs["em_iterations"] = iterations
    return items
