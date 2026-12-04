"""Build a bounded procurement calendar from saved lines and the public forecast snapshot."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from heapq import nsmallest
from typing import Literal
from urllib.parse import urlencode

import pandas as pd

from optivoyage.domain.enums import EventScope
from optivoyage.domain.time import deadline_status, order_deadline, week_start
from optivoyage.optimize.economics import latest_market_quotes, latest_offer_quotes, open_offers
from optivoyage.pipeline.planning import PlanningContext
from optivoyage.pricing.curve import markdown_ladder
from optivoyage.pricing.timing import STALE_QUOTE_AFTER_WEEKS
from optivoyage_api.schemas.models import PlanLine, PlanResponse
from optivoyage_api.schemas.procurement import (
    CalendarItem,
    CalendarKind,
    CalendarWeek,
    ProcurementCalendar,
)

MAX_ITEMS = 2_000
QUOTE_KINDS = {CalendarKind.PURCHASE_WINDOW, CalendarKind.QUOTE_EXPIRY}


@dataclass(frozen=True, slots=True)
class CalendarQuery:
    """Inclusive Monday window, decision week and optional catalog filters."""

    as_of: date
    start: date
    end: date
    kinds: frozenset[CalendarKind]
    destination_id: str | None
    supplier_id: str | None
    status_as_of: date

    def week_in_window(self, week: date) -> bool:
        """Return whether a Monday is in the inclusive request window."""
        return self.start <= week <= self.end


@dataclass(frozen=True, slots=True)
class _Subject:
    destination_id: str | None = None
    supplier_id: str | None = None
    product_id: str | None = None
    plan_id: str | None = None
    offer_id: str | None = None


def _link(path: str, **filters: str | None) -> str:
    query = urlencode({key: value for key, value in filters.items() if value is not None})
    return f"/app/{path}?{query}"


def _dated_item(
    query: CalendarQuery,
    kind: CalendarKind,
    identifier: str,
    day: date,
    title: str,
    detail: str,
    link: str,
    subject: _Subject,
    *,
    stale_quote: bool = False,
) -> CalendarItem | None:
    week = week_start(day).date()
    if kind not in query.kinds or not query.week_in_window(week):
        return None
    days = (day - query.as_of).days
    status: Literal["upcoming", "due_soon", "expired", "stale"] = (
        "expired"
        if days < 0
        else "stale"
        if stale_quote
        else "due_soon"
        if days <= 14
        else "upcoming"
    )
    basis: Literal["observed", "catalog", "projected"]
    if days > 0 or kind in {CalendarKind.MARKDOWN, CalendarKind.RELEASE_DEADLINE}:
        basis = "projected"
    else:
        basis = "catalog" if kind == CalendarKind.EVENT else "observed"
    return CalendarItem(
        id=f"{kind}:{identifier}",
        kind=kind,
        week=week,
        date=day,
        title=title,
        detail=detail,
        link=link,
        status=status,
        basis=basis,
        destination_id=subject.destination_id,
        supplier_id=subject.supplier_id,
        product_id=subject.product_id,
        plan_id=subject.plan_id,
        offer_id=subject.offer_id,
    )


def _quotes(
    query: CalendarQuery,
    subject: _Subject,
    name: str,
    buy_by: date,
    travel_week: date,
    quote_week: date | None,
    identifier: str,
) -> Iterator[CalendarItem]:
    stale = (
        quote_week is not None and (query.as_of - quote_week).days // 7 > STALE_QUOTE_AFTER_WEEKS
    )
    link = (
        _link("orders", plan=subject.plan_id)
        if subject.plan_id
        else _link("pricing", product=subject.product_id, week=travel_week.isoformat())
    )
    for kind, title, detail in (
        (
            CalendarKind.PURCHASE_WINDOW,
            "Purchase window",
            "Weekly ordering window for this supplier quote.",
        ),
        (CalendarKind.QUOTE_EXPIRY, "Quote expiry", "Supplier quote reaches its buy-by date."),
    ):
        item = _dated_item(
            query,
            kind,
            identifier,
            buy_by,
            f"{title} for {name}",
            detail,
            link,
            subject,
            stale_quote=stale,
        )
        if item is not None:
            deadline = order_deadline(buy_by)
            item.order_deadline = deadline
            item.deadline_status = deadline_status(deadline, query.status_as_of)
            yield item


def _quote_weeks(
    context: PlanningContext, products: pd.DataFrame, query: CalendarQuery
) -> dict[tuple[str, date], date]:
    if products.empty or not (QUOTE_KINDS & query.kinds):
        return {}
    quotes = latest_market_quotes(context.store)
    quotes = quotes.loc[quotes["product_id"].isin(products["product_id"])]
    return {
        (str(row.product_id), pd.Timestamp(row.travel_week).date()): pd.Timestamp(
            row.quote_week
        ).date()
        for row in quotes.itertuples(index=False)
    }


def _catalog_quotes(
    context: PlanningContext,
    products: pd.DataFrame,
    query: CalendarQuery,
    quote_weeks: dict[tuple[str, date], date],
) -> Iterator[CalendarItem]:
    if products.empty or not (QUOTE_KINDS & query.kinds):
        return
    offers = open_offers(latest_offer_quotes(context.store), query.as_of)
    offers = offers.loc[offers["available_units"] > 0].merge(
        products[["product_id", "destination_id", "supplier_id", "name"]],
        on="product_id",
        validate="many_to_one",
    )
    for row in offers.itertuples(index=False):
        product_id, offer_id = str(row.product_id), str(row.offer_id)
        travel_week = pd.Timestamp(row.travel_week).date()
        yield from _quotes(
            query,
            _Subject(str(row.destination_id), str(row.supplier_id), product_id, offer_id=offer_id),
            str(row.name),
            pd.Timestamp(row.buy_by).date(),
            travel_week,
            quote_weeks.get((product_id, travel_week)),
            offer_id,
        )


def _plan_items(
    query: CalendarQuery,
    plan_id: str,
    lines: list[PlanLine],
    release_days: dict[str, int],
    quote_weeks: dict[tuple[str, date], date],
) -> Iterator[CalendarItem]:
    for line in lines:
        subject = _Subject(
            line.destination_id, line.supplier_id, line.product_id, plan_id, line.offer_id
        )
        if QUOTE_KINDS & query.kinds:
            yield from _quotes(
                query,
                subject,
                line.product_name,
                line.buy_by,
                line.travel_week,
                quote_weeks.get((line.product_id, line.travel_week)),
                line.line_id,
            )
        days = release_days.get(line.supplier_id)
        if (
            days is not None
            and CalendarKind.RELEASE_DEADLINE in query.kinds
            and days <= (line.travel_week - query.start).days
        ):
            item = _dated_item(
                query,
                CalendarKind.RELEASE_DEADLINE,
                line.line_id,
                line.travel_week - timedelta(days=days),
                f"Release deadline for {line.product_name}",
                f"Supplier release deadline is {days} days before travel.",
                _link("suppliers", supplier=line.supplier_id, plan=plan_id),
                subject,
            )
            if item is not None:
                yield item
        if CalendarKind.MARKDOWN in query.kinds:
            for step in markdown_ladder(line.selling_price, line.salvage_value):
                item = _dated_item(
                    query,
                    CalendarKind.MARKDOWN,
                    f"{line.line_id}:{step.days_before}",
                    line.travel_week - timedelta(days=step.days_before),
                    f"Markdown review for {line.product_name}",
                    f"{step.trigger}. Conditional price INR {step.price:,.2f}.",
                    _link(
                        "pricing",
                        plan=plan_id,
                        product=line.product_id,
                        week=line.travel_week.isoformat(),
                    ),
                    subject,
                )
                if item is not None:
                    yield item


def _events(
    context: PlanningContext, query: CalendarQuery, destination_ids: set[str], plan_id: str | None
) -> Iterator[CalendarItem]:
    if CalendarKind.EVENT not in query.kinds or not destination_ids:
        return
    regions = set(
        context.destinations.loc[
            context.destinations["destination_id"].isin(destination_ids), "region"
        ]
    )
    for row in context.calendar.itertuples(index=False):
        scope_value = str(row.scope_value)
        if row.scope == EventScope.DESTINATION and scope_value not in destination_ids:
            continue
        if row.scope == EventScope.REGION and scope_value not in regions:
            continue
        day = pd.Timestamp(row.start_date).date()
        destination = scope_value if row.scope == EventScope.DESTINATION else query.destination_id
        item = _dated_item(
            query,
            CalendarKind.EVENT,
            str(row.event_id),
            day,
            str(row.name),
            f"Catalog event scheduled through {pd.Timestamp(row.end_date).date().isoformat()}.",
            _link("demand", destination=destination, week=week_start(day).date().isoformat()),
            _Subject(destination_id=destination, plan_id=plan_id),
        )
        if item is not None:
            yield item


def _demand_index(
    context: PlanningContext, query: CalendarQuery, products: pd.DataFrame
) -> dict[date, float]:
    forecast = context.forecast_frame
    selected = forecast.loc[
        forecast["product_id"].isin(products["product_id"])
        & forecast["stay_week"].between(pd.Timestamp(query.start), pd.Timestamp(query.end))
        & (forecast["stay_week"] > pd.Timestamp(query.as_of))
    ]
    return {
        pd.Timestamp(week).date(): float(units)
        for week, units in selected.groupby("stay_week")["q50"].sum().items()
    }


def _peaks(
    query: CalendarQuery, index: dict[date, float], plan_id: str | None
) -> Iterator[CalendarItem]:
    if CalendarKind.DEMAND_PEAK not in query.kinds:
        return
    top = nsmallest((len(index) + 9) // 10, index.items(), key=lambda pair: (-pair[1], pair[0]))
    for week, units in top:
        if units > 0:
            yield CalendarItem(
                id=f"demand_peak:{week.isoformat()}",
                kind=CalendarKind.DEMAND_PEAK,
                week=week,
                date=None,
                title="Projected demand peak",
                detail=f"Top-decile forecast week with {units:,.0f} units of summed median demand.",
                destination_id=query.destination_id,
                supplier_id=query.supplier_id,
                plan_id=plan_id,
                status="due_soon" if (week - query.as_of).days <= 14 else "upcoming",
                basis="projected",
                link=_link("demand", destination=query.destination_id, week=week.isoformat()),
            )


def build_calendar(
    context: PlanningContext,
    query: CalendarQuery,
    timezone: str,
    plan: PlanResponse | None,
    *,
    catalog_matches: bool,
) -> ProcurementCalendar:
    """Collect at most 2,000 sorted milestones and projected weekly median demand units."""
    lines = [
        line
        for line in (plan.lines if plan else ())
        if (query.destination_id is None or line.destination_id == query.destination_id)
        and (query.supplier_id is None or line.supplier_id == query.supplier_id)
    ]
    products = context.products if catalog_matches else context.products.iloc[:0]
    if query.destination_id is not None:
        products = products.loc[products["destination_id"] == query.destination_id]
    if query.supplier_id is not None:
        products = products.loc[products["supplier_id"] == query.supplier_id]
    if plan is not None:
        products = products.loc[products["product_id"].isin({line.product_id for line in lines})]
    destinations = (
        set(context.destinations["destination_id"])
        if catalog_matches
        and plan is None
        and query.destination_id is None
        and query.supplier_id is None
        else set(products["destination_id"])
    )
    quote_weeks = _quote_weeks(context, products, query)
    index = _demand_index(context, query, products) if not products.empty else {}
    sources: list[Iterable[CalendarItem]] = [
        _events(context, query, destinations, plan.plan_id if plan else None),
        _peaks(query, index, plan.plan_id if plan else None),
    ]
    if plan is None:
        sources.append(_catalog_quotes(context, products, query, quote_weeks))
    else:
        release_days = (
            {
                str(row.supplier_id): int(row.release_days)
                for row in context.suppliers.itertuples(index=False)
            }
            if catalog_matches
            else {}
        )
        sources.append(_plan_items(query, plan.plan_id, lines, release_days, quote_weeks))
    items = nsmallest(
        MAX_ITEMS + 1,
        (item for source in sources for item in source),
        key=lambda item: (item.date or item.week, item.kind, item.id),
    )
    weeks = (
        query.start + timedelta(weeks=offset)
        for offset in range((query.end - query.start).days // 7 + 1)
    )
    return ProcurementCalendar(
        as_of=query.as_of,
        timezone=timezone,
        from_week=query.start,
        to_week=query.end,
        weeks=[CalendarWeek(week=week, demand_index=index.get(week)) for week in weeks],
        items=items[:MAX_ITEMS],
        truncated=len(items) > MAX_ITEMS,
    )
