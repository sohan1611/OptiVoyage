"""Observed-outcome attribution for historical procurement decisions."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import typer
from rich.console import Console

from optivoyage.backtest import BacktestRequest, StrategyId, supported_seasons
from optivoyage.backtest.evaluate import evaluation_store, realized_outcomes, realized_result
from optivoyage.backtest.point_in_time import build_point_in_time
from optivoyage.backtest.runner import decide
from optivoyage.backtest.seasons import resolve_seasons
from optivoyage.data.public.evaluate import scaled_budget
from optivoyage.data.store import DatasetStore
from optivoyage.demand.remaining import fit_pickup_profiles

app = typer.Typer(help="Attribute historical strategy outcomes using observed bookings and prices.")


def diagnose(store: DatasetStore, output: Path) -> dict[str, object]:
    """Save per-product/week demand, prices, purchases and exact INR profit attribution.

    Forecasts and decisions use only pre-decision observations. Completed realized
    outcomes are read after fitting and never fed back into decisions. Sales margin
    minus unsold acquisition loss equals realized profit for each item and strategy.
    """
    request = BacktestRequest(
        budget=scaled_budget(store), seed=store.config.seed, seasons=supported_seasons(store)
    )
    summaries = []
    detail: list[pd.DataFrame] = []
    for window in resolve_seasons(store, request.seasons):
        context = build_point_in_time(store, window, seed=request.seed)
        items = context.items
        truth = realized_outcomes(evaluation_store(store), items)
        profiles = fit_pickup_profiles(
            context.snapshot, max_lead=context.snapshot.config.dynamics.max_lead_weeks
        )
        facts = store.table("bookings").rename(columns={"stay_week": "travel_week"})
        facts = facts.loc[facts["booking_week"].ge(window.decision_date)]
        gross = facts.groupby(["product_id", "travel_week"])["units"].sum()
        base = items.copy()
        base["season"] = window.season.value
        base["realized_demand"], base["realized_price"] = truth.demand, truth.price
        base["future_gross_bookings"] = gross.reindex(
            pd.MultiIndex.from_frame(items[["product_id", "travel_week"]]), fill_value=0
        ).to_numpy()
        lead = (
            (items["travel_week"] - pd.Timestamp(context.snapshot.config.as_of)).dt.days // 7
        ).to_numpy(int)
        base["pickup_strength"] = [profiles[str(p)].strength for p in items["product_id"]]
        base["pickup_share"] = [
            profiles[str(product)].fractions[int(lead_week)][1]
            for product, lead_week in zip(items["product_id"], lead, strict=True)
        ]
        base["pickup_ratio_p50"] = [
            profiles[str(product)].ratios[int(lead_week)][3]
            for product, lead_week in zip(items["product_id"], lead, strict=True)
        ]
        summaries.append(
            {
                "season": window.season.value,
                "decision": window.decision_date.date().isoformat(),
                "forecast_p50": float(items["q50"].sum()),
                "realized_net": float(truth.demand.sum()),
                "future_gross": int(base["future_gross_bookings"].sum()),
                "on_books": int(items["on_books"].sum()),
                "retention_mean": float(items["sales_retention"].mean()),
                "p50_bias": float(
                    (items["q50"].sum() - truth.demand.sum()) / max(1, truth.demand.sum())
                ),
                "remaining_wape": float(
                    np.abs(items["q50"] - truth.demand).sum() / max(1, truth.demand.sum())
                ),
                "remaining_method": str(items["remaining_method"].iloc[0])
                if "remaining_method" in items
                else "gross_pickup_proxy",
                "coverage_p10_p90": float(
                    ((truth.demand >= items["q10"]) & (truth.demand <= items["q90"])).mean()
                ),
                "strategies": [],
            }
        )
        rows = []
        for strategy in StrategyId:
            q = decide(
                strategy,
                context,
                request,
                destination_share=0.25,
                supplier_share=0.20,
                realized=truth,
            )
            sold = np.where(truth.price >= items["salvage_value"], np.minimum(q, truth.demand), 0)
            frame = base.assign(
                strategy=strategy.value,
                quantity=q,
                sold=sold,
                unsold=q - sold,
                underbuy=np.maximum(0, truth.demand - q),
                sales_margin=sold * (truth.price - items["unit_cost"]),
                unsold_loss=(q - sold) * (items["unit_cost"] - items["salvage_value"]),
                assumed_price_overstatement=sold * (items["selling_price"] - truth.price),
            )
            result = realized_result(strategy, window.season, items, q, truth, None)
            rows.append(
                {
                    **result.to_dict(),
                    "units_bought": int(q.sum()),
                    "sold_units": float(sold.sum()),
                    "underbuy_units": float(frame["underbuy"].sum()),
                    "sales_margin": float(frame["sales_margin"].sum()),
                    "unsold_loss": float(frame["unsold_loss"].sum()),
                    "price_overstatement_inr": float(frame["assumed_price_overstatement"].sum()),
                    "weighted_buy_cost": float(q @ items["unit_cost"] / max(1, q.sum())),
                    "weighted_realized_price": float(sold @ truth.price / max(1, sold.sum())),
                    "weighted_assumed_price": float(
                        sold @ items["selling_price"] / max(1, sold.sum())
                    ),
                    "budget_utilization": result.spend / request.budget,
                }
            )
            detail.append(frame)
        summaries[-1]["strategies"] = rows
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(detail, ignore_index=True).to_parquet(output.with_suffix(".parquet"), index=False)
    report = {
        "dataset_hash": store.manifest["content_hash"],
        "request": request.to_dict(),
        "seasons": summaries,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return report


@app.command()
def main(
    root: Path = Path("artifacts/public-data/seasonal"),
    dataset: str = "hotels-public",
    output: Path = Path("artifacts/reports/public-hotels-decision.json"),
) -> None:
    """Save auditable season summaries and per-item strategy rows beside the JSON file."""
    diagnose(DatasetStore.open(root, dataset), output)
    Console().print(f"Decision audit: {output}\nItem detail: {output.with_suffix('.parquet')}")


if __name__ == "__main__":
    app()
