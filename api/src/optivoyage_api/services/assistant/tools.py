"""Bounded read-only lookups backed by the active planning services."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Literal, cast
from urllib.parse import urlencode

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from optivoyage.backtest.models import StrategyId
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.dependencies import get_plan_cache
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.analytics import PricingCurve, RiskRequest, TimingAnalysis
from optivoyage_api.schemas.assistant import AssistantContext, AssistantReference, ContextId
from optivoyage_api.schemas.intelligence import ItemForecast, Opportunity
from optivoyage_api.schemas.m4 import SimAlert
from optivoyage_api.schemas.models import Monday, PlanLine, PlanResponse, ProductKind
from optivoyage_api.services.analytics import ReadCache, plan_risk, validate_destination_ids
from optivoyage_api.services.backtests import BacktestStore
from optivoyage_api.services.baked import BakedStore
from optivoyage_api.services.free_profile import compute
from optivoyage_api.services.sessions import SessionStore

logger = logging.getLogger(__name__)
MAX_TOOL_BYTES = 4096


class ToolArgs(BaseModel):
    """Arguments accepted by a registered read-only lookup."""

    model_config = ConfigDict(extra="forbid")


class PlanArgs(ToolArgs):
    """Identify a saved plan."""

    plan_id: ContextId


class LineArgs(PlanArgs):
    """Select the ranking and optional destination for plan lines."""

    sort_by: Literal["expected_profit", "spend", "buy_by", "quantity"] = "expected_profit"
    destination: ContextId | None = None
    limit: int = Field(20, ge=1, le=30, strict=True)


class CatalogArgs(ToolArgs):
    """Search names in the destination and product catalog."""

    query: Annotated[str, Field(min_length=1, max_length=200)]


class OpportunityArgs(ToolArgs):
    """Optional filters and ordering for scored opportunities."""

    destination_id: ContextId | None = None
    kind: ProductKind | None = None
    travel_week: Monday | None = None
    sort: Literal["score", "margin", "demand_gap", "rate_discount", "buy_by"] = "score"
    limit: int = Field(10, ge=1, le=20, strict=True)


class ForecastArgs(ToolArgs):
    """Select a product and optionally one forecast week."""

    product_id: ContextId
    travel_week: Monday | None = None


class PricingArgs(ToolArgs):
    """Select a product and one required travel week."""

    product_id: ContextId
    travel_week: Monday


class SessionArgs(ToolArgs):
    """Identify a saved operational simulation session."""

    session_id: ContextId


@dataclass(frozen=True, slots=True)
class _Section:
    count: int
    rows: list[dict[str, object]]


@dataclass(frozen=True, slots=True)
class _Lookup:
    summary: str
    fields: dict[str, object]
    sections: dict[str, _Section] = field(default_factory=dict)
    references: tuple[AssistantReference, ...] = ()
    ids: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Compact tool content, a client-facing execution summary and verified links."""

    content: str
    summary: str
    references: tuple[AssistantReference, ...] = ()


@dataclass(frozen=True, slots=True)
class _Tool:
    schema: type[ToolArgs]
    description: str
    lookup: Callable[[ToolArgs], _Lookup]


def _tool[T: ToolArgs](schema: type[T], description: str, lookup: Callable[[T], _Lookup]) -> _Tool:
    return _Tool(schema, description, lambda args: lookup(cast(T, args)))


def _section(values: list[dict[str, object]], limit: int, *, total: int | None = None) -> _Section:
    return _Section(len(values) if total is None else total, values[:limit])


_MONEY_KEY = re.compile(
    r"profit|spend|cost|revenue|budget|price|exposure|impact|cvar|var_95|salvage|unit_margin"
    r"|market_rate"
)
_NOT_MONEY_KEY = re.compile(
    r"share|roi|probability|ratio|utilization|sell_through|multiplier|elasticity|_ms|count"
)
# Fractions in [0, 1] that buyers read as percentages.
_FRACTION_KEY = re.compile(r"share|roi|probability|utilization|sell_through|prob_loss|coverage")
_NOT_FRACTION_KEY = re.compile(r"multiplier|elasticity|_ms|count|units")


def inr_text(value: float) -> str:
    """Format INR the way the web app does: crore above 1e7, lakh above 1e5, else rupees."""
    sign = "-" if value < 0 else ""
    amount = abs(value)
    if amount >= 1e7:
        return f"{sign}₹{amount / 1e7:.2f} Cr"
    if amount >= 1e5:
        return f"{sign}₹{amount / 1e5:.2f} L"
    return f"{sign}₹{round(amount):,}"


def with_inr_text(value: object) -> object:
    """Add a `<field>_text` display string next to every INR or fraction field, recursively.

    INR fields get lakh/crore text and fractions such as ROI or shares get percentages.

    Language models convert units unreliably, so tool data carries the display text and the
    system prompt tells the model to quote it rather than recompute amounts.
    """
    if isinstance(value, list):
        return [with_inr_text(item) for item in value]
    if not isinstance(value, dict):
        return value
    result: dict[str, object] = {}
    for key, item in value.items():
        result[key] = with_inr_text(item)
        if (
            isinstance(key, str)
            and isinstance(item, int | float)
            and not isinstance(item, bool)
            and _MONEY_KEY.search(key)
            and not _NOT_MONEY_KEY.search(key)
        ):
            result[f"{key}_text"] = inr_text(float(item))
        elif (
            isinstance(key, str)
            and isinstance(item, int | float)
            and not isinstance(item, bool)
            and _FRACTION_KEY.search(key)
            and not _NOT_FRACTION_KEY.search(key)
        ):
            result[f"{key}_text"] = f"{float(item) * 100:.1f}%"
    return result


def _encode(payload: dict[str, object]) -> str:
    # Keep "₹" literal so replies never show escape sequences copied from tool data.
    return json.dumps(
        with_inr_text(payload), separators=(",", ":"), allow_nan=False, ensure_ascii=False
    )


def _compact(
    source: dict[str, object], fields: dict[str, object], sections: dict[str, _Section]
) -> str:
    # Keep whole JSON rows and the pre-truncation counts. Give each section room before
    # proceeding to the next row so plan lines cannot crowd out diagnostics.
    rows: dict[str, list[dict[str, object]]] = {name: [] for name in sections}
    payload = {**source, **fields, **{f"{k}_count": v.count for k, v in sections.items()}, **rows}
    content = _encode(payload)
    if len(content.encode()) > MAX_TOOL_BYTES:
        return _encode({**source, "error": "Lookup details exceeded the response size limit."})
    pending = {name: iter(section.rows) for name, section in sections.items()}
    while pending:
        for name in tuple(pending):
            row = next(pending[name], None)
            if row is None:
                del pending[name]
                continue
            rows[name].append(row)
            candidate = _encode(payload)
            if len(candidate.encode()) > MAX_TOOL_BYTES:
                rows[name].pop()
                del pending[name]
            else:
                content = candidate
    return content


def _line(line: PlanLine) -> dict[str, object]:
    return line.model_dump(
        mode="json",
        include={
            "line_id",
            "offer_id",
            "product_id",
            "product_name",
            "destination_id",
            "travel_week",
            "buy_by",
            "order_deadline",
            "deadline_status",
            "quantity",
            "unit_cost",
            "selling_price",
            "spend",
            "expected_profit",
            "reasons",
        },
    )


class Grounding:
    """Dispatch one chat's tool calls using only the application's read services."""

    def __init__(
        self, request: Request, planning: PlanningContext, selection: AssistantContext
    ) -> None:
        self.request = request
        self.planning = planning
        self.selection = selection
        self.as_of = planning.store.config.as_of
        self.dataset = planning.store.config.name
        self.simulated = planning.store.manifest.get("dataset_type") != "imported"
        self._tools = {
            "get_plan": _tool(
                PlanArgs, "Read a saved plan, top lines and constraints.", self._plan
            ),
            "list_plan_lines": _tool(LineArgs, "Rank lines in a saved plan.", self._plan_lines),
            "search_catalog": _tool(
                CatalogArgs, "Find destination and product IDs by name.", self._catalog
            ),
            "find_opportunities": _tool(
                OpportunityArgs, "Rank current supplier offers.", self._opportunities
            ),
            "demand_forecast": _tool(
                ForecastArgs, "Read demand quantiles and available drivers.", self._forecast
            ),
            "price_and_timing": _tool(
                PricingArgs, "Read recommended prices and purchase timing.", self._pricing
            ),
            "risk_summary": _tool(
                PlanArgs, "Read simulated portfolio risk for a saved plan.", self._risk
            ),
            "backtest_summary": _tool(
                ToolArgs, "Summarize the latest completed seasonal comparison.", self._backtest
            ),
            "live_ops_status": _tool(
                SessionArgs,
                "Read simulation KPIs and priority-ordered open alerts.",
                self._live_ops,
            ),
        }

    def definitions(self) -> list[dict[str, object]]:
        """Return the chat endpoint's function schemas for the nine read-only tools."""
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": tool.schema.model_json_schema(),
                },
            }
            for name, tool in self._tools.items()
        ]

    def execute(self, name: str, arguments: str) -> ToolResult:
        """Validate JSON arguments, returning compact evidence or an actionable error."""
        ids: dict[str, str] = {}
        source: dict[str, object] = {
            "as_of": self.as_of.isoformat(),
            "dataset": self.dataset,
            "simulated": self.simulated,
            "ids": ids,
        }
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(_encode({**source, "error": "Unknown tool."}), "Unknown lookup")
        try:
            args = tool.schema.model_validate_json(arguments)
        except ValidationError:
            return ToolResult(
                _encode({**source, "error": "Invalid arguments. Check the required tool fields."}),
                "Invalid lookup arguments",
            )
        for key in ("plan_id", "product_id", "destination_id", "session_id"):
            if (value := getattr(args, key, None)) is not None:
                ids[key] = value
        try:
            result = tool.lookup(args)
            ids.update(result.ids)
            return ToolResult(
                _compact(source, result.fields, result.sections), result.summary, result.references
            )
        except ProblemError as exc:
            logger.warning("Assistant lookup failed status=%d", exc.status)
            error = exc.detail[:500]
        except (KeyError, ValueError):
            logger.warning("Assistant lookup failed status=422")
            error = "No data for these arguments. Check the IDs and forecast horizon."
        except Exception:
            logger.warning("Assistant lookup failed status=500")
            error = "The data for this lookup is temporarily unavailable."
        return ToolResult(_compact(source, {"error": error}, {}), "Lookup unavailable")

    def _reference(
        self,
        kind: Literal["plan", "product", "session", "backtest", "opportunities", "page"],
        identifier: str,
        label: str,
        page: str,
        **search: str | None,
    ) -> AssistantReference:
        params = {"plan": self.selection.plan_id, **search}
        query = urlencode({key: value for key, value in params.items() if value is not None})
        path = f"/app/{page}" + (f"?{query}" if query else "")
        return AssistantReference(kind=kind, id=identifier, label=label, path=path)

    def _saved_plan(self, plan_id: str) -> PlanResponse:
        plan = get_plan_cache(self.request).get(plan_id)
        if plan is None:
            raise ProblemError(404, "Not Found", "Unknown plan_id. Select a saved plan.")
        return plan

    def _plan(self, args: PlanArgs) -> _Lookup:
        plan = self._saved_plan(args.plan_id)
        lines = sorted(plan.lines, key=lambda row: (-row.expected_profit, row.line_id))
        request = plan.request.model_dump(mode="json")
        # Retain small selections and distinguish all candidates from an empty shortlist.
        for key in (
            "include_offer_ids",
            "exclude_offer_ids",
            "locked_quantities",
            "destination_ids",
        ):
            value = request[key]
            if value is not None and len(value) > 4:
                request.pop(key)
                request[f"{key}_count"] = len(value)
        return _Lookup(
            "Read plan settings, results and constraints",
            {
                "request": request,
                "metrics": plan.metrics.model_dump(mode="json"),
                "solver": plan.solver.model_dump(mode="json"),
                "empty_reason": plan.empty_reason,
                "created_at": plan.created_at.isoformat(),
                "plan_as_of": plan.as_of.isoformat() if plan.as_of is not None else None,
            },
            {
                "lines": _section([_line(row) for row in lines[:20]], 20, total=len(lines)),
                "constraints": _section(
                    [row.model_dump(mode="json") for row in plan.constraints], 5
                ),
                "excluded": _section(
                    [row.model_dump(mode="json") for row in plan.excluded[:20]],
                    20,
                    total=len(plan.excluded),
                ),
            },
            (
                self._reference(
                    "plan", plan.plan_id, "Purchase plan", "command-center", plan=plan.plan_id
                ),
            ),
        )

    def _plan_lines(self, args: LineArgs) -> _Lookup:
        plan = self._saved_plan(args.plan_id)
        destination = args.destination.casefold().strip() if args.destination else None
        lines = [
            row
            for row in plan.lines
            if destination is None
            or destination in (row.destination_id.casefold(), row.destination_name.casefold())
        ]
        if args.sort_by == "buy_by":
            lines.sort(key=lambda row: (row.buy_by, row.line_id))
        else:
            lines.sort(key=lambda row: (-getattr(row, args.sort_by), row.line_id))
        return _Lookup(
            "Read ranked plan lines",
            {"sort_by": args.sort_by, "destination": args.destination},
            {
                "lines": _section(
                    [_line(row) for row in lines[: args.limit]], args.limit, total=len(lines)
                )
            },
            (
                self._reference(
                    "plan", plan.plan_id, "Plan lines", "command-center", plan=plan.plan_id
                ),
            ),
        )

    def _catalog(self, args: CatalogArgs) -> _Lookup:
        query = args.query.strip()
        if not query:
            raise ValueError("Blank query")
        destinations = self.planning.destinations
        products = self.planning.products
        matches = destinations.loc[
            destinations["name"].str.contains(query, case=False, regex=False),
            ["destination_id", "name"],
        ].sort_values("destination_id")
        items = products.loc[
            products["name"].str.contains(query, case=False, regex=False),
            ["product_id", "name", "destination_id", "kind"],
        ].sort_values("product_id")
        return _Lookup(
            "Searched destination and product names",
            {},
            {
                "destinations": _section(
                    matches.head(10).to_dict("records"), 10, total=len(matches)
                ),
                "products": _section(items.head(10).to_dict("records"), 10, total=len(items)),
            },
            (self._reference("page", "opportunities", "Browse opportunities", "opportunities"),),
        )

    def _opportunities(self, args: OpportunityArgs) -> _Lookup:
        if args.destination_id is not None:
            validate_destination_ids(self.planning, [args.destination_id], "destination_id")
        items = self.planning.items
        item_ids = (
            items.loc[items["travel_week"].dt.date == args.travel_week, "item_id"].tolist()
            if args.travel_week is not None
            else None
        )
        page = self.planning.opportunities(
            args.destination_id, args.kind, len(items), item_ids=item_ids
        )
        ranked = list(page.items)
        if args.sort == "buy_by":
            ranked.sort(key=lambda row: (row.buy_by is None, row.buy_by, row.item_id))
        elif args.sort != "score":
            ranked.sort(key=lambda row: (-getattr(row, args.sort), row.item_id))
        rows = [
            Opportunity.at(row, self.as_of).model_dump(
                mode="json", exclude={"score_components", "supplier_name", "destination_name"}
            )
            for row in ranked[: args.limit]
        ]
        return _Lookup(
            "Read ranked supplier offers",
            {
                "sort": args.sort,
                "travel_week": args.travel_week.isoformat() if args.travel_week else None,
                "kind": args.kind,
            },
            {"opportunities": _section(rows, args.limit, total=page.total)},
            (self._reference("opportunities", "opportunities", "Opportunities", "opportunities"),),
        )

    def _forecast(self, args: ForecastArgs) -> _Lookup:
        product_id = args.product_id
        if not bool((self.planning.products["product_id"] == product_id).any()):
            raise ProblemError(404, "Not Found", "Unknown product_id. Search the catalog first.")
        frame = self.planning.forecast_frame
        rows = frame.loc[frame["product_id"] == product_id].sort_values("stay_week")
        if args.travel_week is not None:
            rows = rows.loc[rows["stay_week"].dt.date == args.travel_week]
        if rows.empty:
            raise ProblemError(404, "Not Found", "No demand forecast for this product and week.")
        week = rows.iloc[0]["stay_week"].date()
        drivers: list[dict[str, object]] = []
        reason = None
        if self.request.app.state.settings.profile == "free":
            store = cast(BakedStore, self.request.app.state.baked_store)
            try:
                forecast = store.item(product_id, week)
            except ProblemError as exc:
                if exc.status != 503:
                    raise
                reason = exc.detail
            else:
                drivers = [driver.model_dump(mode="json") for driver in forecast.drivers]
        else:
            forecast = ItemForecast.model_validate(self.planning.item_forecast(product_id, week))
            drivers = [driver.model_dump(mode="json") for driver in forecast.drivers]
        quantiles = [
            {
                "travel_week": day.date().isoformat(),
                "p10": float(p10),
                "p50": float(p50),
                "p90": float(p90),
            }
            for day, p10, p50, p90 in rows[["stay_week", "q10", "q50", "q90"]]
            .head(20)
            .itertuples(index=False, name=None)
        ]
        return _Lookup(
            "Read demand quantiles and available drivers",
            {"driver_week": week.isoformat(), "drivers_unavailable_reason": reason},
            {
                "forecast": _section(quantiles, 20, total=len(rows)),
                "drivers": _section(drivers, 10),
            },
            (self._reference("product", product_id, "Demand forecasts", "demand"),),
        )

    def _pricing(self, args: PricingArgs) -> _Lookup:
        product_id, week = args.product_id, args.travel_week
        price = PricingCurve.model_validate(self.planning.pricing_curve(product_id, week))
        timing = TimingAnalysis.model_validate(self.planning.timing_analysis(product_id, week))
        return _Lookup(
            "Read pricing and purchase timing",
            {
                "pricing": price.model_dump(mode="json", exclude={"points", "markdown_ladder"}),
                "timing": timing.model_dump(mode="json", exclude={"points"}),
            },
            {
                "price_points_by_expected_profit": _section(
                    [
                        point.model_dump(mode="json")
                        for point in sorted(
                            price.points, key=lambda point: (-point.expected_profit, point.price)
                        )[:8]
                    ],
                    8,
                    total=len(price.points),
                ),
                "markdown_ladder": _section(
                    [row.model_dump(mode="json") for row in price.markdown_ladder], 10
                ),
                "timing_points": _section(
                    [row.model_dump(mode="json") for row in timing.points], 12
                ),
            },
            (
                self._reference(
                    "product",
                    product_id,
                    "Pricing and timing",
                    "pricing",
                    product=product_id,
                    week=week.isoformat(),
                ),
            ),
        )

    def _risk(self, args: PlanArgs) -> _Lookup:
        with compute(self.request):
            report = plan_risk(
                RiskRequest(plan_id=args.plan_id, n_scenarios=10_000, seed=7),
                self.planning,
                self._saved_plan(args.plan_id),
                cast(ReadCache, self.request.app.state.analytics_cache),
            )
        return _Lookup(
            "Read simulated portfolio risk",
            report.model_dump(
                mode="json",
                exclude={"histogram", "contributions", "by_destination", "stress_results"},
            ),
            {
                "by_destination": _section(
                    [row.model_dump(mode="json") for row in report.by_destination], 15
                )
            },
            (self._reference("plan", args.plan_id, "Plan risk", "risk", plan=args.plan_id),),
        )

    def _backtest(self, args: ToolArgs) -> _Lookup:
        identifier, report = cast(BacktestStore, self.request.app.state.backtests).latest_with_id()
        results = {(row.season, row.strategy): row for row in report.results}
        seasons: list[dict[str, object]] = []
        led = 0
        for season in report.request.seasons:
            plan = results.get((season, StrategyId.OPTIVOYAGE))
            baseline = results.get((season, StrategyId.NEWSVENDOR_GREEDY))
            if plan is None or baseline is None:
                continue
            profit_delta = plan.realized_profit - baseline.realized_profit
            led += int(profit_delta > 0)
            seasons.append(
                {
                    "season": season,
                    "profit_delta": profit_delta,
                    "worst_5pct_profit_delta": (
                        baseline.cvar_95 - plan.cvar_95
                        if plan.cvar_95 is not None and baseline.cvar_95 is not None
                        else None
                    ),
                }
            )
        positive_oracle = any(
            row.strategy == StrategyId.ORACLE and row.total_realized_profit > 0
            for row in report.summary
        )
        totals = [
            row.model_dump(mode="json", exclude={"share_of_oracle"})
            | {"share_of_oracle": row.share_of_oracle if positive_oracle else None}
            for row in report.summary
        ]
        return _Lookup(
            "Read proof totals and seasonal comparisons",
            {
                "generated_at": report.generated_at.isoformat(),
                "oracle": "Hindsight benchmark",
                "seasons_led_vs_newsvendor": led,
                "seasons_compared": len(seasons),
            },
            {"totals": _section(totals, 5), "seasons_vs_newsvendor": _section(seasons, 12)},
            (self._reference("backtest", identifier, "Backtest proof", "proof"),),
            {"backtest_id": identifier},
        )

    def _live_ops(self, args: SessionArgs) -> _Lookup:
        sessions = cast(SessionStore, self.request.app.state.sim_sessions)
        session, alerts = sessions.status_with_open_alerts(args.session_id)
        return _Lookup(
            "Read simulation KPIs and open alerts",
            session.model_dump(mode="json"),
            {
                "open_alerts": _section(
                    [
                        SimAlert.model_validate(row.to_dict()).model_dump(mode="json")
                        for row in alerts[:15]
                    ],
                    15,
                    total=len(alerts),
                ),
            },
            (
                self._reference(
                    "session",
                    session.session_id,
                    "Live Ops",
                    "live-ops",
                    plan=session.plan_id,
                    session=session.session_id,
                ),
            ),
            {"plan_id": session.plan_id},
        )
