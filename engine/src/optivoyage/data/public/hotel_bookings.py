"""Hotel Booking Demand observations, room-night aggregation and simulated procurement."""

import json
import logging
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import typer
import yaml
from rich.console import Console

from optivoyage.config import DynamicsConfig
from optivoyage.contracts import CONTRACTS, check_references
from optivoyage.data.public.sources import HOTELS_CITATION, HOTELS_URL, source_fingerprint

logger = logging.getLogger(__name__)
app = typer.Typer(help="Prepare real Portuguese hotel demand with explicitly simulated supply.")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
HOTELS = {
    "City Hotel": ("lisbon", "Lisbon", "LIS", 38.72, -9.14, "city"),
    "Resort Hotel": ("algarve", "Algarve", "FAO", 37.02, -7.93, "beach"),
}
REQUIRED_COLUMNS = {
    "hotel",
    "is_canceled",
    "lead_time",
    "arrival_date_year",
    "arrival_date_month",
    "arrival_date_day_of_month",
    "stays_in_weekend_nights",
    "stays_in_week_nights",
    "reserved_room_type",
    "adr",
    "reservation_status_date",
}


@dataclass(frozen=True, slots=True)
class HotelOptions:
    """Explicit historical clock, fixed INR/EUR conversion and synthetic supply parameters."""

    history_start: date = date(2015, 7, 6)
    as_of: date = date(2017, 8, 27)
    horizon_end: date = date(2017, 9, 4)
    eur_inr: float = 90.0
    min_room_bookings: int = 100
    wholesale_margin: float = 0.25
    capacity_multiplier: float = 1.20
    offer_capacity_share: float = 0.30
    release_days: int = 14
    refund_share: float = 0.50
    seed: int = 7

    def __post_init__(self) -> None:
        if not self.history_start < self.as_of < self.horizon_end:
            raise ValueError("Require history_start < as_of < horizon_end")
        if not np.isfinite(self.eur_inr) or self.eur_inr <= 0:
            raise ValueError("eur_inr must be positive finite INR per EUR")
        if self.min_room_bookings < 1 or self.release_days < 0 or self.seed < 0:
            raise ValueError("Require min_room_bookings >= 1, release_days/seed >= 0")
        for name, value in (
            ("wholesale_margin", self.wholesale_margin),
            ("refund_share", self.refund_share),
            ("offer_capacity_share", self.offer_capacity_share),
        ):
            if not np.isfinite(value) or not 0 < value < 1:
                raise ValueError(f"{name} must lie strictly between zero and one")
        if not np.isfinite(self.capacity_multiplier) or self.capacity_multiplier < 1:
            raise ValueError("capacity_multiplier must be finite and >= 1")


@dataclass(frozen=True, slots=True)
class HotelBundle:
    """Canonical tables, weekly observed ADR statistics and auditable conversion metadata."""

    tables: dict[str, pd.DataFrame]
    adr_statistics: pd.DataFrame
    provenance: dict[str, object]
    max_lead_weeks: int


def _monday(values: pd.Series) -> pd.Series:
    return (
        (values - pd.to_timedelta(values.dt.day_of_week, unit="D"))
        .dt.normalize()
        .astype("datetime64[ns]")
    )


def _integer_column(raw: pd.DataFrame, column: str) -> pd.Series:
    values = pd.to_numeric(raw[column], errors="raise")
    if values.isna().any() or not np.isfinite(values).all() or (values % 1 != 0).any():
        raise ValueError(f"{column} must contain finite whole numbers")
    return values.astype("int64")


def build_tables(raw: pd.DataFrame, options: HotelOptions = HotelOptions()) -> HotelBundle:
    """Convert N reservation rows into whole room-nights and real INR ADR observations.

    One record is treated as one reserved room. Each night belongs to its actual
    stay week, while booking dates are arrival minus recorded lead days. Rare
    hotel/room pairs and invalid/nonpositive ADR rows are excluded, never imputed.
    Supply and compatibility attributes are deterministic assumptions, not facts.
    """
    if missing := REQUIRED_COLUMNS - set(raw):
        raise ValueError(f"Hotel CSV is missing columns: {sorted(missing)}")
    if raw.empty:
        raise ValueError("Hotel CSV contains no reservations")
    frame = raw.copy().reset_index(drop=True)
    unknown = set(frame["hotel"].dropna()) - HOTELS.keys()
    if unknown or frame["hotel"].isna().any():
        raise ValueError(f"Unknown or missing hotel labels: {sorted(unknown)}")
    for column in (
        "lead_time",
        "arrival_date_year",
        "arrival_date_day_of_month",
        "stays_in_weekend_nights",
        "stays_in_week_nights",
        "is_canceled",
    ):
        frame[column] = _integer_column(frame, column)
    if (frame[["lead_time", "stays_in_weekend_nights", "stays_in_week_nights"]] < 0).any().any():
        raise ValueError("Lead time and stay nights must be nonnegative")
    if not frame["is_canceled"].isin([0, 1]).all():
        raise ValueError("is_canceled must contain only 0 or 1")
    month = frame["arrival_date_month"].map({name: n for n, name in enumerate(MONTHS, 1)})
    frame["arrival"] = pd.to_datetime(
        {
            "year": frame["arrival_date_year"],
            "month": month,
            "day": frame["arrival_date_day_of_month"],
        },
        errors="raise",
    ).astype("datetime64[ns]")
    if frame["arrival"].isna().any():
        raise ValueError("Arrival months must be full English month names")
    frame["booked"] = frame["arrival"] - pd.to_timedelta(frame["lead_time"], unit="D")
    frame["cancelled"] = pd.to_datetime(
        frame["reservation_status_date"], format="%Y-%m-%d", errors="raise"
    ).astype("datetime64[ns]")
    if frame.loc[frame["is_canceled"].eq(1), "cancelled"].isna().any():
        raise ValueError("Canceled reservations require reservation_status_date")
    frame["nights"] = frame["stays_in_weekend_nights"] + frame["stays_in_week_nights"]
    frame["adr"] = pd.to_numeric(frame["adr"], errors="raise")
    exclusions: dict[str, int] = {}

    def exclude(mask: pd.Series, reason: str) -> None:
        nonlocal frame
        exclusions[reason] = int(mask.sum())
        frame = frame.loc[~mask].copy()

    exclude(~np.isfinite(frame["adr"]) | frame["adr"].le(0), "nonpositive_or_missing_adr")
    exclude(frame["nights"].eq(0), "zero_nights")
    exclude(frame["reserved_room_type"].isna(), "missing_reserved_room_type")
    if not frame["reserved_room_type"].str.fullmatch(r"[A-Z]+").all():
        raise ValueError("Reserved room type must be a nonempty uppercase room code")
    exclude(
        frame["is_canceled"].eq(1) & frame["cancelled"].lt(frame["booked"]),
        "cancellation_before_booking",
    )
    # Weekly observations include the entire containing week only up to the explicit day cutoff.
    exclude(frame["booked"].gt(pd.Timestamp(options.as_of)), "booked_after_as_of")
    frame["destination_id"] = frame["hotel"].map({k: v[0] for k, v in HOTELS.items()})
    frame["product_id"] = frame["destination_id"] + "-" + frame["reserved_room_type"].str.lower()
    counts = frame.groupby("product_id")["product_id"].transform("size")
    rare = sorted(frame.loc[counts.lt(options.min_room_bookings), "product_id"].unique().tolist())
    exclude(counts.lt(options.min_room_bookings), "rare_room_type")
    if frame.empty:
        raise ValueError("No reservations remain; lower the rarity threshold or inspect input")
    # Repeat by reservation length, then vectorize the day offsets within each reservation.
    nights = frame.loc[frame.index.repeat(frame["nights"])].copy()
    offsets = nights.groupby(level=0, sort=False).cumcount()
    nights["stay_date"] = nights["arrival"] + pd.to_timedelta(offsets, unit="D")
    nights["stay_week"] = _monday(nights["stay_date"])
    nights["booking_week"] = _monday(nights["booked"])
    nights["cancel_week"] = _monday(nights["cancelled"])
    first = pd.Timestamp(options.history_start)
    last = pd.Timestamp(options.horizon_end)
    inside = nights["stay_week"].between(first, last)
    excluded_nights = int((~inside).sum())
    nights = nights.loc[inside].copy()
    if nights.empty:
        raise ValueError("No room-nights fall inside the declared stay interval")
    nights["inr_price"] = nights["adr"] * options.eur_inr
    bookings = nights.groupby(
        ["product_id", "booking_week", "stay_week"], as_index=False, sort=True
    ).agg(units=("inr_price", "size"), avg_price=("inr_price", "mean"))
    canceled = nights["is_canceled"].eq(1) & nights["cancelled"].le(pd.Timestamp(options.as_of))
    late = canceled & nights["cancel_week"].gt(nights["stay_week"])
    cancellations = (
        nights.loc[canceled & ~late]
        .groupby(["product_id", "cancel_week", "stay_week"], as_index=False, sort=True)
        .agg(units=("inr_price", "size"))
    )
    # An ADR is dated to the inferred booking event. It is a transaction-derived proxy,
    # not a scraped market quote and never a full-stay statistic backdated to early leads.
    quotes = bookings.rename(columns={"booking_week": "quote_week", "avg_price": "market_rate"})[
        ["product_id", "quote_week", "stay_week", "market_rate"]
    ].copy()
    statistics = nights.groupby(["product_id", "stay_week"], as_index=False).agg(
        room_nights=("inr_price", "size"),
        mean_inr=("inr_price", "mean"),
        median_inr=("inr_price", "median"),
        min_inr=("inr_price", "min"),
        max_inr=("inr_price", "max"),
    )
    peaks = bookings.groupby(["product_id", "stay_week"])["units"].sum().groupby("product_id").max()
    rates = nights.groupby("product_id")["inr_price"].mean()
    products = nights[
        ["product_id", "destination_id", "hotel", "reserved_room_type"]
    ].drop_duplicates()
    products = products.assign(
        kind="hotel_room",
        supplier_id=products["destination_id"] + "-synthetic-supplier",
        name=products["hotel"] + " / reserved " + products["reserved_room_type"],
        star_band=4,
        room_type="standard",
        origin=None,
        capacity=np.ceil(products["product_id"].map(peaks) * options.capacity_multiplier).astype(
            "int64"
        ),
        base_rate=products["product_id"].map(rates),
        lot_size=1,
        min_units=0,
    ).drop(columns=["hotel", "reserved_room_type"])
    products = products.sort_values("product_id").reset_index(drop=True)
    destinations = pd.DataFrame(
        [
            {
                "destination_id": slug,
                "name": name,
                "country": "Portugal",
                "airport": airport,
                "lat": lat,
                "lon": lon,
                "dest_type": kind,
                "region": "middle_east",
                "currency": "EUR",
                "seasonality_profile": "europe_summer",
                "demand_index": 1.0,
                "growth_rate": 0.0,
                "price_level": 1.0,
                "is_international": True,
            }
            for slug, name, airport, lat, lon, kind in HOTELS.values()
            if slug in set(products["destination_id"])
        ]
    )
    suppliers = pd.DataFrame(
        {
            "supplier_id": destinations["destination_id"] + "-synthetic-supplier",
            "name": destinations["name"] + " simulated procurement",
            "kind": "hotel_group",
            "release_days": options.release_days,
            "refund_share": options.refund_share,
            "payment_terms": "prepaid",
            "currency": "EUR",
        }
    )
    # Use the latest ADR actually observed at each offer snapshot, without extrapolating prices.
    targets = quotes[["product_id", "stay_week"]].drop_duplicates()
    snapshots = pd.concat(
        [
            targets.assign(offer_week=targets["stay_week"] - pd.Timedelta(weeks=lead))
            for lead in DynamicsConfig().offer_leads
        ],
        ignore_index=True,
    )
    snapshots = snapshots.loc[snapshots["offer_week"].le(pd.Timestamp(options.as_of))]
    observed_quotes = quotes.rename(columns={"quote_week": "price_observed_week"})
    offers = pd.merge_asof(
        snapshots.sort_values("offer_week"),
        observed_quotes.sort_values("price_observed_week"),
        left_on="offer_week",
        right_on="price_observed_week",
        by=["product_id", "stay_week"],
        direction="backward",
    ).dropna(subset=["market_rate"])
    unavailable_snapshots = len(snapshots) - len(offers)
    offers = offers.merge(
        products[["product_id", "capacity"]], on="product_id", validate="many_to_one"
    )
    offers = offers.assign(
        offer_id=offers["product_id"]
        + "-"
        + offers["stay_week"].dt.strftime("%Y%m%d")
        + "-"
        + offers["offer_week"].dt.strftime("%Y%m%d"),
        travel_week=offers["stay_week"],
        unit_cost=offers["market_rate"] * (1 - options.wholesale_margin),
        block_size=1,
        min_units=0,
        available_units=np.maximum(
            1, np.floor(offers["capacity"] * options.offer_capacity_share)
        ).astype("int64"),
        release_days=options.release_days,
        refund_share=options.refund_share,
    )
    offers = offers[
        [
            "offer_id",
            "product_id",
            "travel_week",
            "offer_week",
            "unit_cost",
            "block_size",
            "min_units",
            "available_units",
            "release_days",
            "refund_share",
        ]
    ]
    tables = {
        "destinations": destinations,
        "suppliers": suppliers,
        "products": products,
        "bookings": bookings,
        "cancellations": cancellations,
        "rate_quotes": quotes,
        "allotment_offers": offers,
    }
    if offers.empty:
        raise ValueError("No offer has a previously observed ADR at the default offer leads")
    tables = {
        name: CONTRACTS[name].validate(value).reset_index(drop=True)
        for name, value in tables.items()
    }
    if errors := check_references(tables):
        raise ValueError("; ".join(errors))
    max_lead = max(
        int(((bookings["stay_week"] - bookings["booking_week"]).dt.days // 7).max()),
        max(DynamicsConfig().offer_leads),
    )
    provenance: dict[str, object] = {
        "source_url": HOTELS_URL,
        "citation": HOTELS_CITATION,
        "license": "CC BY 4.0",
        "parameters": {
            key: value.isoformat() if isinstance(value, date) else value
            for key, value in asdict(options).items()
        },
        "input_reservations": len(raw),
        "retained_reservations": len(frame),
        "retained_room_nights": len(nights),
        "excluded_reservations": exclusions,
        "dropped_room_types": rare,
        "outside_interval_room_nights": excluded_nights,
        "late_cancellation_room_nights_omitted": int(late.sum()),
        "offer_snapshots_without_visible_price_omitted": unavailable_snapshots,
        "max_lead_weeks": max_lead,
        "real_columns": {
            "bookings": "Inferred booking week, actual stay-night week, room-night count and weighted ADR * eur_inr; includes canceled bookings.",
            "cancellations": "is_canceled and reservation_status_date; nights canceled after their stay week omitted, never redated.",
            "rate_quotes": "Room-night-weighted ADR by inferred booking week and stay week; transaction price proxy, not independent market quotes.",
        },
        "synthetic_columns": {
            "destinations": "IDs/name/country/airport/lat/lon/type are location-level annotations, not exact hotel identity; region=middle_east is a schema placeholder, not geography; currency=EUR; seasonality_profile=europe_summer; demand_index=price_level=1; growth_rate=0; is_international=true.",
            "suppliers": "Every column is synthetic: one per hotel, slug-derived ID/name, kind=hotel_group, release_days/refund_share from parameters, payment_terms=prepaid, currency=EUR.",
            "products": "IDs/names derive from hotel and original reserved code; kind=hotel_room, supplier_id synthetic, star_band=4 and room_type=standard compatibility placeholders, origin=null, capacity=ceil(full-sample peak gross weekly room-nights * capacity_multiplier), base_rate=full-sample room-night-weighted observed ADR in INR, lot_size=1, min_units=0.",
            "allotment_offers": "Every row is simulated: IDs from product/travel/offer dates; offer_week=travel_week minus offer_leads; unit_cost=latest visible actual quote * (1-wholesale_margin); block_size=1; min_units=0; available_units=max(1,floor(capacity * offer_capacity_share)); release_days/refund_share from parameters. Snapshots are alternatives, not additive.",
        },
        "offer_leads": list(DynamicsConfig().offer_leads),
        "missing_tables": ["searches", "calendar_events", "trend_index", "fx_rates"],
        "caveats": [
            "One reservation is assumed to represent one room; no room-count column is available.",
            "Full-sample product selection, peak capacity and base-rate metadata are retrospective and may leak scale into rolling evaluation.",
            "No synthetic bookings, ADR fills, search intent, events or FX series; currency conversion is fixed, not historical FX.",
            "Arrival coverage starts midweek in July 2015 and ends August 2017; initial partial week excluded; late August and subsequent stays are incomplete.",
            "ADRs are final reservation records and may have been amended after booking; booking-time price availability is an assumption.",
            "Unobserved lost demand and absent search exposure make capacity-based reconstruction a proxy, not truth.",
        ],
    }
    return HotelBundle(tables, statistics, provenance, max_lead)


def prepare(
    raw_path: Path,
    output: Path,
    options: HotelOptions = HotelOptions(),
    with_calendar: bool = False,
) -> Path:
    """Write new canonical Parquets, provenance and an importer mapping; never overwrite a bundle.

    ``with_calendar`` adds Portuguese national and district holidays plus long weekends
    as ``calendar_events`` (real, published dates; see ``calendars.py``).
    """
    bundle = build_tables(pd.read_csv(raw_path), options)
    if with_calendar:
        from optivoyage.data.public.calendars import portugal_events

        years = range(options.history_start.year, options.horizon_end.year + 1)
        bundle.tables["calendar_events"] = portugal_events(years)
        missing = cast(list[str], bundle.provenance.get("missing_tables", []))
        bundle.provenance["missing_tables"] = [n for n in missing if n != "calendar_events"]
    output.mkdir(parents=True, exist_ok=False)
    for name, frame in bundle.tables.items():
        frame.to_parquet(output / f"{name}.parquet", index=False)
    bundle.adr_statistics.to_parquet(output / "adr-statistics.parquet", index=False)
    provenance = {
        **bundle.provenance,
        "raw_source": {"file": str(raw_path.resolve()), **source_fingerprint(raw_path)},
    }
    (output / "provenance.json").write_text(
        json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
    )
    mapping = {
        "version": 1,
        "history_start": options.history_start.isoformat(),
        "as_of": options.as_of.isoformat(),
        "horizon_end": options.horizon_end.isoformat(),
        "seed": options.seed,
        "max_lead_weeks": bundle.max_lead_weeks,
        "tables": {name: {"source": f"{name}.parquet"} for name in bundle.tables},
    }
    path = output / "mapping.yaml"
    path.write_text(yaml.safe_dump(mapping, sort_keys=False), encoding="utf-8")
    logger.info("Prepared %s room-nights in %s", len(bundle.tables["bookings"]), output)
    return path


@app.command("download")
def download_command(
    downloaded_on: str = typer.Option(..., help="Explicit ISO download date, YYYY-MM-DD."),
    raw_root: Path = Path("artifacts/public-data/raw"),
) -> None:
    """Fetch the allowlisted CSV and record its explicitly supplied download date."""
    from optivoyage.data.public.sources import download_hotels

    Console().print(str(download_hotels(raw_root, downloaded_on=date.fromisoformat(downloaded_on))))


@app.command("prepare")
def prepare_command(
    raw: Path = Path("artifacts/public-data/raw/hotel-bookings/hotels.csv"),
    output: Path = Path("artifacts/public-data/canonical/hotels-complete"),
    min_room_bookings: int = 100,
    eur_inr: float = 90.0,
    with_calendar: bool = typer.Option(False, help="Add Portuguese holidays as calendar_events."),
) -> None:
    """Aggregate reservations into canonical observations and document synthetic supply."""
    path = prepare(
        raw,
        output,
        HotelOptions(min_room_bookings=min_room_bookings, eur_inr=eur_inr),
        with_calendar=with_calendar,
    )
    Console().print(str(path))


if __name__ == "__main__":
    app()
