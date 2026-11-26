"""OpenFlights source receipts and static Indian airport and route attributes."""

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.request import build_opener

import numpy as np
import pandas as pd

from optivoyage.data.public.sources import _ApprovedRedirects, source_fingerprint

BASE_URL = "https://raw.githubusercontent.com/jpatokal/openflights/master/data/"
SOURCE_FILES = ("airports.dat", "routes.dat")
ATTRIBUTION = "OpenFlights Airport Database and OpenFlights/Airline Route Mapper Route Database"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
CONTENTS_LICENSE_URL = "https://opendatacommons.org/licenses/dbcl/1-0/"
MAX_FILE_BYTES = 8_000_000
METRO_IATA = frozenset({"BLR", "BOM", "CCU", "DEL", "HYD", "MAA"})
FEATURE_COLUMNS = (
    "openflights_distance_km",
    "openflights_operating_airlines",
    "openflights_origin_hub_degree",
    "openflights_destination_hub_degree",
    "openflights_metro_pair",
)
ALIASES = {
    "aizawl": "AJL",
    "allahabad prayagraj": "IXD",
    "bathinda": "BUP",
    "bengaluru": "BLR",
    "chennai": "MAA",
    "cuddapah kadapa": "CDP",
    "dharamsala": "DHM",
    "goa dabolim south goa": "GOI",
    "hisar": "HSS",
    "hyderabad": "HYD",  # Scheduled passenger airport, distinct from Begumpet (BPM).
    "kozhikode": "CCJ",
    "kullu": "KUU",
    "mangalore mangaluru": "IXE",
    "mumbai mumbai": "BOM",
    "nasik": "ISK",
    "patna": "PAT",
    "pondicherry puducherry": "PNY",
    "prayagraj": "IXD",
    "simla": "SLV",
    "thiruvananthapuram": "TRV",
    "tiruchirapally": "TRZ",
    "vidyanagar": "VDY",
    "vijaywada": "VGA",
    "visakhapatnam": "VTZ",
    "vishakhapatnam visakhapatnam": "VTZ",
}
# Bare labels can refer to a different airport than the one in this snapshot.
UNRESOLVED_NAMES = frozenset({"goa", "rajkot", "rajkot international"})


@dataclass(frozen=True, slots=True)
class OpenFlightsCatalog:
    """Indian airports and directed domestic nonstop pairs from the source snapshot."""

    airports: pd.DataFrame
    routes: pd.DataFrame


@dataclass(frozen=True, slots=True)
class RouteFeatures:
    """One feature row per original DGCA series, with resolved IATA endpoints when available."""

    frame: pd.DataFrame

    def match_report(self, series: pd.Index | None = None) -> dict[str, object]:
        """Count endpoint resolution and historical route overlap over distinct directed series."""
        frame = self.frame if series is None else self.frame.loc[self.frame["series"].isin(series)]
        missing_origin = frame["origin_iata"].isna()
        missing_destination = frame["destination_iata"].isna()
        resolved = int((~missing_origin & ~missing_destination).sum())
        listed = int(frame["listed_in_routes"].sum())
        return {
            "directional_series": len(frame),
            "resolved_both_endpoints": resolved,
            "endpoint_match_rate": resolved / len(frame) if len(frame) else None,
            "present_in_route_snapshot": listed,
            "route_snapshot_match_rate": listed / len(frame) if len(frame) else None,
            "unmatched_names": sorted(
                set(frame.loc[missing_origin, "origin"])
                | set(frame.loc[missing_destination, "destination"])
            ),
        }


def download_openflights(root: Path, *, downloaded_on: date) -> list[dict[str, object]]:
    """Retrieve the two UTF-8 data files with a per-file byte cap and SHA-256 receipts."""
    root.mkdir(parents=True, exist_ok=True)
    receipts = [_retrieve(root, name, downloaded_on) for name in SOURCE_FILES]
    lines = ["# OpenFlights source receipts", "", f"Data by {ATTRIBUTION}.", ""]
    for receipt in receipts:
        lines.extend([f"## {receipt['file']}", ""])
        lines.extend(f"- {key}: {value}" for key, value in receipt.items() if key != "file")
        lines.append("")
    (root / "SOURCES.md").write_text("\n".join(lines), encoding="utf-8")
    return receipts


def _retrieve(root: Path, name: str, downloaded_on: date) -> dict[str, object]:
    target, receipt_path = root / name, root / f"{name}.receipt.json"
    url = BASE_URL + name
    partial = root / f"{name}.part"
    output = partial.open("xb")
    try:
        with output:
            if target.exists():
                if not receipt_path.is_file():
                    raise FileExistsError(
                        f"Existing {name} has no source receipt; use a fresh directory"
                    )
                receipt: dict[str, object] = json.loads(receipt_path.read_text(encoding="utf-8"))
                if receipt.get("url") != url or any(
                    receipt.get(key) != value for key, value in source_fingerprint(target).items()
                ):
                    raise ValueError(f"Existing {name} differs from its source receipt")
                return receipt
            with build_opener(_ApprovedRedirects()).open(url, timeout=60) as response:
                data = response.read(MAX_FILE_BYTES + 1)
            if not 0 < len(data) <= MAX_FILE_BYTES:
                raise ValueError(f"OpenFlights {name} is empty or exceeds {MAX_FILE_BYTES} bytes")
            output.write(data)
        receipt = {
            "file": name,
            "url": url,
            "download_date": downloaded_on.isoformat(),
            **source_fingerprint(partial),
            "license": "ODbL 1.0",
            "license_url": LICENSE_URL,
            "contents_license_url": CONTENTS_LICENSE_URL,
            "attribution": ATTRIBUTION,
            "source_page": "https://openflights.org/data",
        }
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        partial.rename(target)
    finally:
        partial.unlink(missing_ok=True)
    return receipt


def load_catalog(root: Path) -> OpenFlightsCatalog:
    """Read headerless OpenFlights CSV dumps into Indian airports and served nonstop pairs."""
    airport_fields = [
        "id",
        "name",
        "city",
        "country",
        "iata",
        "icao",
        "lat",
        "lon",
        "altitude",
        "timezone",
        "dst",
        "tz",
        "type",
        "source",
    ]
    airports = pd.read_csv(
        root / "airports.dat",
        names=airport_fields,
        dtype={"id": str},
        keep_default_na=False,
    )
    airports = airports.loc[
        airports["country"].eq("India") & airports["type"].eq("airport"),
        ["id", "name", "city", "iata", "icao", "lat", "lon"],
    ].replace(r"\N", np.nan)
    with_iata = airports.loc[airports["iata"].str.fullmatch("[A-Z]{3}", na=False)]
    if with_iata["iata"].duplicated().any() or airports["id"].duplicated().any():
        raise ValueError("OpenFlights Indian airports require unique airport IDs and IATA codes")
    if not np.isfinite(with_iata[["lat", "lon"]].to_numpy(float)).all():
        raise ValueError("OpenFlights Indian airports require finite coordinates")

    route_fields = [
        "airline",
        "airline_id",
        "origin",
        "origin_id",
        "destination",
        "destination_id",
        "codeshare",
        "stops",
        "equipment",
    ]
    routes = pd.read_csv(
        root / "routes.dat",
        names=route_fields,
        dtype={"airline_id": str, "origin_id": str, "destination_id": str, "stops": str},
        keep_default_na=False,
    )
    routes = routes.loc[routes["stops"].eq("0")].copy()
    ids = with_iata.set_index("id")["iata"]
    codes = dict(zip(with_iata["icao"], with_iata["iata"], strict=True))
    codes.update({iata: iata for iata in with_iata["iata"]})
    for side in ("origin", "destination"):
        source_id = routes[f"{side}_id"]
        routes[f"{side}_iata"] = source_id.map(ids).where(
            ~source_id.isin([r"\N", ""]), routes[side].map(codes)
        )
    routes = routes.dropna(subset=["origin_iata", "destination_iata"])
    routes = routes.loc[routes["origin_iata"].ne(routes["destination_iata"])].copy()
    # Codeshares identify the marketing carrier. Count only known operating carriers.
    operator = routes["airline_id"].where(
        ~routes["airline_id"].isin([r"\N", ""]),
        routes["airline"].where(~routes["airline"].isin([r"\N", ""])),
    )
    routes["operating_carrier"] = operator.where(routes["codeshare"].ne("Y"))
    pairs = (
        routes.groupby(["origin_iata", "destination_iata"])["operating_carrier"]
        .nunique()
        .rename("openflights_operating_airlines")
        .reset_index()
    )
    return OpenFlightsCatalog(airports.reset_index(drop=True), pairs)


def _name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip().removesuffix(" airport")


def _airport_names(airports: pd.DataFrame) -> dict[str, str]:
    candidates: dict[str, set[str]] = {}
    for row in airports.itertuples(index=False):
        for value in (row.iata, row.city, row.name):
            if isinstance(value, str) and (key := _name_key(value)):
                candidates.setdefault(key, set()).add(row.iata)
    names = {key: next(iter(codes)) for key, codes in candidates.items() if len(codes) == 1}
    for key in UNRESOLVED_NAMES:
        names.pop(key, None)
    available = set(airports["iata"])
    names.update({key: iata for key, iata in ALIASES.items() if iata in available})
    return names


def dgca_route_features(panel: pd.DataFrame, catalog: OpenFlightsCatalog) -> RouteFeatures:
    """Map DGCA directional labels to IATA codes and attach numeric static attributes.

    Haversine distance is in km. Hub degree counts unique domestic nonstop
    neighbors in either direction. Operating carrier counts are directional.
    Missing coordinates/airport attributes remain null. A resolved pair absent
    from the historical routes has a zero carrier count in that snapshot.
    """
    frame = panel.loc[
        panel["origin"].ne(panel["destination"]), ["series", "origin", "destination"]
    ].drop_duplicates()
    if frame["series"].duplicated().any():
        raise ValueError("DGCA route feature join requires one endpoint pair per series")
    airports = catalog.airports.dropna(subset=["iata"]).set_index("iata", drop=False)
    names = _airport_names(airports)
    for side in ("origin", "destination"):
        frame[f"{side}_iata"] = frame[side].map(_name_key).map(names)
    frame = frame.merge(
        catalog.routes, on=["origin_iata", "destination_iata"], how="left", validate="many_to_one"
    )
    resolved = frame["origin_iata"].notna() & frame["destination_iata"].notna()
    carrier_count = frame["openflights_operating_airlines"]
    frame["listed_in_routes"] = carrier_count.notna()
    frame["openflights_operating_airlines"] = carrier_count.fillna(0).where(resolved)

    pairs = catalog.routes[["origin_iata", "destination_iata"]]
    reverse = pairs.rename(
        columns={"origin_iata": "destination_iata", "destination_iata": "origin_iata"}
    )
    degree = pd.concat([pairs, reverse]).groupby("origin_iata")["destination_iata"].nunique()
    for side in ("origin", "destination"):
        code = frame[f"{side}_iata"]
        frame[f"openflights_{side}_hub_degree"] = code.map(degree).fillna(0).where(code.notna())
    frame["openflights_metro_pair"] = (
        (frame["origin_iata"].isin(METRO_IATA) & frame["destination_iata"].isin(METRO_IATA))
        .astype(float)
        .where(resolved)
    )
    origin = np.radians(
        airports.loc[:, ["lat", "lon"]].reindex(frame["origin_iata"]).to_numpy(float)
    )
    destination = np.radians(
        airports.loc[:, ["lat", "lon"]].reindex(frame["destination_iata"]).to_numpy(float)
    )
    haversine = (
        np.sin((destination[:, 0] - origin[:, 0]) / 2) ** 2
        + np.cos(origin[:, 0])
        * np.cos(destination[:, 0])
        * np.sin((destination[:, 1] - origin[:, 1]) / 2) ** 2
    )
    frame["openflights_distance_km"] = 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(haversine, 0, 1)))
    return RouteFeatures(frame.sort_values("series").reset_index(drop=True))
