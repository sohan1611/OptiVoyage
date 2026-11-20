"""Cached observed-data planning context and transport-independent plan records."""

import logging
from dataclasses import dataclass
from datetime import date
from time import perf_counter
from typing import Literal, Self

import numpy as np
import pandas as pd

from optivoyage.data.store import DatasetStore
from optivoyage.demand.baseline import QUANTILE_COLUMNS, Forecaster, SeasonalNaiveForecaster
from optivoyage.demand.registry import load_latest, train_and_save
from optivoyage.domain.time import week_start, weeks_between
from optivoyage.features.modeling import FeatureTable, build_modeling_table
from optivoyage.opportunity.scorer import OpportunityPage, score_items
from optivoyage.optimize.distributions import QuantileDistributions
from optivoyage.optimize.economics import build_economics
from optivoyage.optimize.greedy import allocate_greedy
from optivoyage.optimize.newsvendor import critical_ratio, expected_profit
from optivoyage.optimize.reasons import ReasonCode, reason_codes

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PlanParameters:
    """INR budget, absolute spending caps and optional inclusive travel-week filters."""

    budget: float
    mode: str = "fast"
    risk_aversion: float = 0.5
    alpha: float = 0.95
    max_destination_share: float = 0.25
    max_supplier_share: float = 0.2
    destination_ids: tuple[str, ...] | None = None
    kinds: tuple[str, ...] | None = None
    horizon_start: date | None = None
    horizon_end: date | None = None


@dataclass(frozen=True, slots=True)
class PlanLine:
    """One purchased item/week, with INR economics and expected unit outcomes."""

    line_id: str
    product_id: str
    product_name: str
    kind: str
    destination_id: str
    destination_name: str
    supplier_id: str
    supplier_name: str
    travel_week: date
    offer_id: str
    buy_by: date
    quantity: int
    lot_size: int
    unit_cost: float
    selling_price: float
    salvage_value: float
    spend: float
    demand_p10: float
    demand_p50: float
    demand_p90: float
    expected_sales: float
    expected_profit: float
    sell_through_probability: float
    critical_ratio: float
    reasons: tuple[ReasonCode, ...]


@dataclass(frozen=True, slots=True)
class PlanMetrics:
    """Portfolio totals in INR and units; ratios are zero for an empty purchase."""

    budget: float
    spend: float
    budget_utilization: float
    expected_revenue: float
    expected_profit: float
    expected_roi: float
    units_bought: int
    expected_units_sold: float
    expected_sell_through: float
    expected_unsold_units: float
    expected_unsold_cost: float
    expected_lost_sales_units: float
    candidates_considered: int
    lines: int
    method: str
    solve_ms: float


@dataclass(frozen=True, slots=True)
class AllocationSlice:
    """Spend and profit in INR, and purchased units for one portfolio segment."""

    key: str
    label: str
    spend: float
    units: int
    expected_profit: float


@dataclass(frozen=True, slots=True)
class PlanAllocation:
    """Descending-spend slices by destination, product kind and travel week."""

    by_destination: tuple[AllocationSlice, ...]
    by_kind: tuple[AllocationSlice, ...]
    by_week: tuple[AllocationSlice, ...]


@dataclass(frozen=True, slots=True)
class PlanResult:
    """Engine plan without transport identifiers or wall-clock timestamps."""

    metrics: PlanMetrics
    allocation: PlanAllocation
    lines: tuple[PlanLine, ...]


def _slices(lines: tuple[PlanLine, ...], dimension: str) -> tuple[AllocationSlice, ...]:
    groups: dict[str, AllocationSlice] = {}
    for line in lines:
        key = str(getattr(line, dimension))
        label = line.destination_name if dimension == "destination_id" else key
        prior = groups.get(key, AllocationSlice(key, label, 0, 0, 0))
        groups[key] = AllocationSlice(
            key,
            label,
            prior.spend + line.spend,
            prior.units + line.quantity,
            prior.expected_profit + line.expected_profit,
        )
    return tuple(sorted(groups.values(), key=lambda value: (-value.spend, value.key)))


@dataclass(frozen=True, slots=True)
class PlanningContext:
    """Immutable references to cached features, catalog dimensions and candidate demand."""

    store: DatasetStore
    features: FeatureTable
    forecaster: Forecaster
    items: pd.DataFrame
    distributions: QuantileDistributions
    destinations: pd.DataFrame
    products: pd.DataFrame
    suppliers: pd.DataFrame
    reasons: tuple[tuple[ReasonCode, ...], ...]

    @classmethod
    def build(
        cls,
        store: DatasetStore,
        *,
        forecaster: Literal["auto", "baseline", "lightgbm"] = "auto",
    ) -> Self:
        """Cache freshest weekly forecasts; baseline skips models, auto allows a training fallback.

        Explicit lightgbm selection propagates loading/training failures instead of
        silently substituting the baseline. Demand is in units and economics in INR.
        """
        if forecaster not in {"auto", "baseline", "lightgbm"}:
            raise ValueError("forecaster must be auto, baseline or lightgbm")
        horizon = weeks_between(store.config.as_of, store.config.horizon_end)
        leads = tuple(range(1, max(12, len(horizon) - 1) + 1))
        features = build_modeling_table(store, decision_leads=leads)
        active_forecaster: Forecaster
        if forecaster == "baseline":
            active_forecaster = SeasonalNaiveForecaster().fit(features)
        else:
            try:
                registered = load_latest(store)
                active_forecaster = registered if registered is not None else train_and_save(store)
            except Exception as exc:
                if forecaster == "lightgbm":
                    raise
                logger.warning(
                    "Probabilistic forecast training failed; using seasonal naive: %s", exc
                )
                active_forecaster = SeasonalNaiveForecaster().fit(features)
        frame = features.frame
        future = frame.loc[
            ~frame["is_train"] & (frame["decision_week"] <= week_start(store.config.as_of))
        ].sort_values("decision_week")
        future = future.drop_duplicates(["product_id", "stay_week"], keep="last")
        forecast = active_forecaster.predict(future)
        inputs = future[
            ["product_id", "stay_week", "hist_same_week_last_year", "cal_event_intensity"]
        ]
        forecast = forecast.merge(inputs, on=["product_id", "stay_week"], validate="one_to_one")
        history = frame.loc[frame["is_train"], ["product_id", "stay_week", "sold_out"]]
        history = history.drop_duplicates(["product_id", "stay_week"])
        history["stay_week"] += pd.Timedelta(weeks=52)
        forecast = forecast.merge(
            history.rename(columns={"sold_out": "sold_out_last_year"}),
            on=["product_id", "stay_week"],
            how="left",
        )
        items = (
            build_economics(store)
            .merge(
                forecast.rename(columns={"stay_week": "travel_week"}),
                on=["product_id", "travel_week"],
                validate="one_to_one",
            )
            .sort_values("item_id")
            .reset_index(drop=True)
        )
        items["sold_out_last_year"] = items["sold_out_last_year"].fillna(0).astype(bool)
        reasons = tuple(
            reason_codes(
                p50=row.q50,
                last_year=row.hist_same_week_last_year,
                sold_out_last_year=row.sold_out_last_year,
                cost=row.unit_cost,
                market_rate=row.market_rate,
                price=row.selling_price,
                event_intensity=row.cal_event_intensity,
                refund_share=row.refund_share,
            )
            for row in items.itertuples(index=False)
        )
        return cls(
            store,
            features,
            active_forecaster,
            items,
            QuantileDistributions(items[QUANTILE_COLUMNS].to_numpy(dtype=np.float64)),
            store.table("destinations"),
            store.table("products"),
            store.table("suppliers"),
            reasons,
        )

    def opportunities(
        self,
        destination_id: str | None = None,
        kind: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> OpportunityPage:
        """Rank cached planner candidates by score; filter before counting and pagination."""
        if limit < 0 or offset < 0:
            raise ValueError("limit and offset must be nonnegative")
        records = score_items(self.items, distributions=self.distributions, reasons=self.reasons)
        filtered = sorted(
            (
                item
                for item in records
                if (destination_id is None or item.destination_id == destination_id)
                and (kind is None or item.kind == kind)
            ),
            key=lambda item: (-item.score, item.item_id),
        )
        return OpportunityPage(
            tuple(filtered[offset : offset + limit]), len(filtered), limit, offset
        )

    def make_plan(self, request: PlanParameters) -> PlanResult:
        """Allocate a filtered future-item universe; compute all totals on identical distributions."""
        started = perf_counter()
        if request.mode != "fast":
            raise ValueError("Only fast planning is currently available")
        if (
            request.horizon_start is not None
            and request.horizon_end is not None
            and request.horizon_start > request.horizon_end
        ):
            raise ValueError("horizon_start must be on or before horizon_end")
        mask = pd.Series(True, index=self.items.index)
        if request.destination_ids is not None:
            mask &= self.items["destination_id"].isin(request.destination_ids)
        if request.kinds is not None:
            mask &= self.items["kind"].isin(request.kinds)
        if request.horizon_start is not None:
            mask &= self.items["travel_week"] >= pd.Timestamp(request.horizon_start)
        if request.horizon_end is not None:
            mask &= self.items["travel_week"] <= pd.Timestamp(request.horizon_end)
        items = self.items.loc[mask]
        dist = (
            self.distributions
            if bool(mask.all())
            else QuantileDistributions(items[QUANTILE_COLUMNS].to_numpy(dtype=np.float64))
        )
        allocation = allocate_greedy(
            items,
            request.budget,
            request.max_destination_share,
            request.max_supplier_share,
            distributions=dist,
        )
        q = allocation.quantities
        c, p, v = (
            items[column].to_numpy(dtype=np.float64)
            for column in ("unit_cost", "selling_price", "salvage_value")
        )
        sales = dist.expected_min(q)
        overage = np.maximum(0, q - sales)
        profit = expected_profit(dist, q, p, c, v)
        ratio = critical_ratio(p, c, v)
        sellthrough = 1 - dist.cdf(np.nextafter(q.astype(float), -np.inf))
        lines = tuple(
            PlanLine(
                str(row.item_id),
                str(row.product_id),
                str(row.product_name),
                str(row.kind),
                str(row.destination_id),
                str(row.destination_name),
                str(row.supplier_id),
                str(row.supplier_name),
                row.travel_week.date(),
                str(row.offer_id),
                row.buy_by.date(),
                int(q[i]),
                int(row.lot_size),
                float(c[i]),
                float(p[i]),
                float(v[i]),
                float(q[i] * c[i]),
                float(row.q10),
                float(row.q50),
                float(row.q90),
                float(sales[i]),
                float(profit[i]),
                float(sellthrough[i]),
                float(ratio[i]),
                self.reasons[index],
            )
            for i, (index, row) in enumerate(
                zip(items.index, items.itertuples(index=False), strict=True)
            )
            if q[i] > 0
        )
        lines = tuple(sorted(lines, key=lambda line: (-line.spend, line.line_id)))
        spend, units, sold = float(q @ c), int(q.sum()), float(sales.sum())
        total_profit = float(profit.sum())
        metrics = PlanMetrics(
            request.budget,
            spend,
            spend / request.budget,
            float((p * sales + v * overage).sum()),
            total_profit,
            total_profit / spend if spend else 0,
            units,
            sold,
            sold / units if units else 0,
            float(overage.sum()),
            float(((c - v) * overage).sum()),
            float(dist.expected_shortfall(q).sum()),
            len(items),
            len(lines),
            "greedy_lagrangian",
            (perf_counter() - started) * 1000,
        )
        return PlanResult(
            metrics,
            PlanAllocation(
                _slices(lines, "destination_id"),
                _slices(lines, "kind"),
                _slices(lines, "travel_week"),
            ),
            lines,
        )
