"""Curated destinations and reproducible, fictional hotel and airline inventory."""

import csv
from dataclasses import asdict, dataclass
from io import StringIO
from math import asin, cos, radians, sin, sqrt

import numpy as np
import pandas as pd

from optivoyage.config import SimulationConfig
from optivoyage.contracts import CONTRACTS, validate
from optivoyage.domain.enums import (
    DestinationType,
    PaymentTerms,
    ProductKind,
    Region,
    RoomType,
    SupplierKind,
)
from optivoyage.domain.models import Destination, Product, Supplier
from optivoyage.twin.calendar import build_calendar
from optivoyage.utils.rng import make_rng, spawn

_DESTINATION_CSV = """goa,Goa,India,west_india,beach,GOI,15.4909,73.8278,INR,beach_india,1.6,0.08,1.10
jaipur,Jaipur,India,north_india,heritage,JAI,26.9124,75.7873,INR,heritage_india,1.3,0.07,0.95
udaipur,Udaipur,India,north_india,heritage,UDR,24.5854,73.7125,INR,heritage_india,0.9,0.09,1.15
agra,Agra,India,north_india,heritage,AGR,27.1767,78.0081,INR,heritage_india,0.8,0.04,0.80
varanasi,Varanasi,India,north_india,spiritual,VNS,25.3176,82.9739,INR,spiritual,0.8,0.12,0.75
rishikesh,Rishikesh,India,north_india,spiritual,DED,30.0869,78.2676,INR,spiritual,0.6,0.10,0.80
manali,Manali,India,north_india,hill,KUU,32.2432,77.1892,INR,hill_india,1.0,0.08,0.90
shimla,Shimla,India,north_india,hill,SLV,31.1048,77.1734,INR,hill_india,0.8,0.05,0.85
leh,Leh-Ladakh,India,north_india,hill,IXL,34.1526,77.5771,INR,himalaya_summer,0.6,0.14,1.10
srinagar,Srinagar,India,north_india,hill,SXR,34.0837,74.7973,INR,hill_india,0.7,0.15,0.95
darjeeling,Darjeeling,India,east_india,hill,IXB,27.0360,88.2627,INR,hill_india,0.5,0.06,0.80
gangtok,Gangtok,India,northeast_india,hill,IXB,27.3389,88.6065,INR,hill_india,0.5,0.11,0.85
kochi,Kochi,India,south_india,backwater,COK,9.9312,76.2673,INR,kerala,0.9,0.07,0.90
munnar,Munnar,India,south_india,hill,COK,10.0889,77.0595,INR,kerala,0.7,0.08,0.90
alleppey,Alleppey,India,south_india,backwater,COK,9.4981,76.3388,INR,kerala,0.6,0.07,0.95
ooty,Ooty,India,south_india,hill,CJB,11.4102,76.6950,INR,hill_india,0.6,0.05,0.80
port_blair,Port Blair (Andaman),India,islands_india,island,IXZ,11.6234,92.7265,INR,island_india,0.6,0.12,1.25
puducherry,Puducherry,India,south_india,beach,PNY,11.9416,79.8083,INR,beach_india,0.5,0.06,0.85
hampi,Hampi,India,south_india,heritage,VDY,15.3350,76.4600,INR,heritage_india,0.4,0.09,0.70
mumbai,Mumbai,India,west_india,city,BOM,19.0760,72.8777,INR,city_india,1.4,0.05,1.20
delhi,Delhi,India,north_india,city,DEL,28.6139,77.2090,INR,city_india,1.4,0.05,1.05
bengaluru,Bengaluru,India,south_india,city,BLR,12.9716,77.5946,INR,city_india,1.1,0.06,1.00
kolkata,Kolkata,India,east_india,city,CCU,22.5726,88.3639,INR,city_india,0.8,0.04,0.80
rann_of_kutch,Rann of Kutch,India,west_india,desert,BHJ,23.8300,69.6700,INR,desert_winter,0.3,0.10,1.00
dubai,Dubai,UAE,middle_east,city,DXB,25.2048,55.2708,AED,middle_east,1.5,0.09,1.40
abu_dhabi,Abu Dhabi,UAE,middle_east,city,AUH,24.4539,54.3773,AED,middle_east,0.6,0.10,1.35
singapore,Singapore,Singapore,southeast_asia,city,SIN,1.3521,103.8198,SGD,southeast_asia,1.1,0.07,1.60
bangkok,Bangkok,Thailand,southeast_asia,city,BKK,13.7563,100.5018,THB,southeast_asia,1.2,0.10,0.90
phuket,Phuket,Thailand,southeast_asia,beach,HKT,7.8804,98.3923,THB,southeast_asia_beach,0.9,0.11,1.00
bali,Bali,Indonesia,southeast_asia,beach,DPS,-8.6705,115.2126,IDR,southeast_asia_beach,1.0,0.13,1.00
kuala_lumpur,Kuala Lumpur,Malaysia,southeast_asia,city,KUL,3.1390,101.6869,MYR,southeast_asia,0.7,0.08,0.90
maldives,Maldives,Maldives,south_asia,island,MLE,4.1755,73.5093,USD,maldives,0.7,0.09,2.20
colombo,Colombo,Sri Lanka,south_asia,city,CMB,6.9271,79.8612,LKR,southeast_asia_beach,0.5,0.12,0.80
kathmandu,Kathmandu,Nepal,south_asia,city,KTM,27.7172,85.3240,NPR,hill_international,0.5,0.08,0.70
da_nang,Da Nang,Vietnam,southeast_asia,beach,DAD,16.0544,108.2022,VND,southeast_asia_beach,0.6,0.30,0.80
baku,Baku,Azerbaijan,central_asia,city,GYD,40.4093,49.8671,AZN,europe_summer,0.4,0.35,1.00"""

DESTINATIONS: tuple[Destination, ...] = tuple(
    Destination(
        destination_id=row[0],
        name=row[1],
        country=row[2],
        region=Region(row[3]),
        dest_type=DestinationType(row[4]),
        airport=row[5],
        lat=float(row[6]),
        lon=float(row[7]),
        currency=row[8],
        seasonality_profile=row[9],
        demand_index=float(row[10]),
        growth_rate=float(row[11]),
        price_level=float(row[12]),
        is_international=row[2] != "India",
    )
    for row in csv.reader(StringIO(_DESTINATION_CSV))
)

HUB_COORDINATES: dict[str, tuple[float, float]] = {
    "DEL": (28.5562, 77.1000),
    "BOM": (19.0896, 72.8656),
    "BLR": (13.1986, 77.7066),
    "MAA": (12.9941, 80.1709),
    "HYD": (17.2403, 78.4294),
    "CCU": (22.6547, 88.4467),
}
_HOTEL_GROUPS = (
    "Auralune Hospitality",
    "Saffronvale Lodgings",
    "Cloudmere Retreats",
    "Velora Hotels",
    "Coralfern Hospitality",
    "Amberquill Resorts",
    "Moonharbor Lodgings",
    "Silvergrove Retreats",
    "Lotusmere Hotels",
    "Sunweave Hospitality",
)
_AIRLINES = ("Aerovia", "Monsoon Air", "Saffron Wings", "Coral Airways", "Himalaya Connect")
_PREFIXES = (
    "Auralune",
    "Cloudmere",
    "Velora",
    "Coralfern",
    "Amberquill",
    "Moonharbor",
    "Silvergrove",
    "Lotusmere",
    "Sunweave",
    "Mistbloom",
    "Starlinden",
    "Dawnpetal",
)
_SUFFIXES = ("Court", "Haven", "Terrace", "House", "Grove", "Retreat", "Gardens", "Pavilion")


@dataclass(frozen=True, slots=True)
class Catalog:
    """Validated dimension tables and their explicit simulation configuration."""

    config: SimulationConfig
    destinations: pd.DataFrame
    suppliers: pd.DataFrame
    products: pd.DataFrame
    calendar_events: pd.DataFrame

    def __post_init__(self) -> None:
        for name in ("destinations", "suppliers", "products", "calendar_events"):
            object.__setattr__(self, name, validate(name, getattr(self, name).copy(deep=True)))

    def summary(self) -> dict[str, int]:
        """Return row counts, splitting hotel room and flight block inventory products."""
        return {
            "destinations": len(self.destinations),
            "suppliers": len(self.suppliers),
            "hotel_products": int((self.products["kind"] == ProductKind.HOTEL_ROOM).sum()),
            "flight_products": int((self.products["kind"] == ProductKind.FLIGHT_BLOCK).sum()),
            "events": len(self.calendar_events),
        }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in km on a spherical Earth of radius 6371.0088 km."""
    phi1, phi2 = radians(lat1), radians(lat2)
    delta_phi, delta_lon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(delta_phi / 2) ** 2 + cos(phi1) * cos(phi2) * sin(delta_lon / 2) ** 2
    return 6371.0088 * 2 * asin(sqrt(min(1.0, max(0.0, a))))


def _suppliers(rng: np.random.Generator) -> list[Supplier]:
    rows = []
    for kind, names in (
        (SupplierKind.HOTEL_GROUP, _HOTEL_GROUPS),
        (SupplierKind.AIRLINE, _AIRLINES),
    ):
        for name in names:
            rows.append(
                Supplier(
                    name.lower().replace(" ", "-"),
                    name,
                    kind,
                    int(rng.choice([7, 14, 21, 30])),
                    float(rng.choice([0.0, 0.25, 0.5, 0.75])),
                    PaymentTerms(str(rng.choice(list(PaymentTerms)))),
                    "INR",
                )
            )
    return rows


def _hotels(
    config: SimulationConfig,
    destinations: list[Destination],
    groups: list[Supplier],
    rng: np.random.Generator,
) -> list[Product]:
    rows: list[Product] = []
    names = [f"{prefix} {suffix}" for prefix in _PREFIXES for suffix in _SUFFIXES]
    for destination in destinations:
        name_indices = rng.choice(len(names), config.hotels_per_destination, replace=False)
        for hotel_number, name_index in enumerate(name_indices, start=1):
            star = int(rng.choice([3, 4, 5], p=[0.35, 0.45, 0.20]))
            group = groups[int(rng.integers(len(groups)))]
            low, high = {3: (20, 60), 4: (15, 45), 5: (10, 30)}[star]
            for room_type in config.room_types:
                rate = {3: 3000, 4: 5500, 5: 10000}[star] * destination.price_level
                rate *= 1.35 if room_type == RoomType.DELUXE else 1.0
                rate *= float(rng.lognormal(sigma=0.10))
                room_code = "std" if room_type == RoomType.STANDARD else "dlx"
                rows.append(
                    Product(
                        f"{destination.destination_id}-h{hotel_number:02d}-{room_code}",
                        ProductKind.HOTEL_ROOM,
                        destination.destination_id,
                        group.supplier_id,
                        f"{names[int(name_index)]} {destination.name} — {room_type.value.title()}",
                        star,
                        room_type,
                        None,
                        int(rng.integers(low, high + 1)) * 7,
                        float(round(rate / 50) * 50),
                        5,
                        int(rng.choice([0, 10, 20])),
                    )
                )
    return rows


def _flights(
    config: SimulationConfig,
    destinations: list[Destination],
    airlines: list[Supplier],
    rng: np.random.Generator,
) -> list[Product]:
    rows: list[Product] = []
    used: set[str] = set()
    for destination in destinations:
        distances = {
            hub: haversine_km(*HUB_COORDINATES[hub], destination.lat, destination.lon)
            for hub in config.hubs
            if hub != destination.airport
        }
        if destination.is_international:
            hubs = [hub for hub in HUB_COORDINATES if hub in distances]
        else:
            hubs = sorted(
                (hub for hub in distances if distances[hub] >= 250),
                key=lambda hub: (distances[hub], hub),
            )
        for hub in hubs[: config.max_routes_per_destination]:
            # Shared destination airports (e.g. Kochi/Munnar/Alleppey) need distinct IDs.
            available = [
                airline
                for airline in airlines
                if f"{hub}-{destination.airport}-{airline.supplier_id}".lower() not in used
            ]
            airline = available[int(rng.integers(len(available)))]
            product_id = f"{hub}-{destination.airport}-{airline.supplier_id}".lower()
            used.add(product_id)
            international = destination.is_international
            rate = (9000 + 6.0 * distances[hub]) if international else (3500 + 4.0 * distances[hub])
            rate *= float(rng.lognormal(sigma=0.08))
            capacity = int(rng.integers(30, 111) if international else rng.integers(40, 141))
            rows.append(
                Product(
                    product_id,
                    ProductKind.FLIGHT_BLOCK,
                    destination.destination_id,
                    airline.supplier_id,
                    f"{airline.name} {hub}-{destination.airport}",
                    None,
                    None,
                    hub,
                    capacity,
                    float(round(rate / 50) * 50),
                    10,
                    int(rng.choice([0, 20])),
                )
            )
    return rows


def build_catalog(config: SimulationConfig) -> Catalog:
    """Build validated dimensions with INR prices and weekly room-night/seat capacities.

    Three spawned streams isolate supplier terms, hotel inventory and flight inventory.
    Curated destination order and hub plausibility order are independent of the seed.
    """
    supplier_rng, hotel_rng, flight_rng = spawn(make_rng(config.seed), 3)
    destinations = [
        d
        for d in DESTINATIONS
        if config.destinations == "all" or d.destination_id in config.destinations
    ]
    suppliers = _suppliers(supplier_rng)
    hotel_groups = [s for s in suppliers if s.kind == SupplierKind.HOTEL_GROUP]
    airlines = [s for s in suppliers if s.kind == SupplierKind.AIRLINE]
    products = _hotels(config, destinations, hotel_groups, hotel_rng)
    products.extend(_flights(config, destinations, airlines, flight_rng))

    def frame(name: str, records: list[dict[str, object]]) -> pd.DataFrame:
        return pd.DataFrame(records, columns=list(CONTRACTS[name].to_schema().columns))

    return Catalog(
        config=config,
        destinations=frame("destinations", [asdict(d) for d in destinations]),
        suppliers=frame("suppliers", [asdict(s) for s in suppliers]),
        products=frame("products", [asdict(p) for p in products]),
        calendar_events=build_calendar(
            config.history_start,
            config.horizon_end,
            [d.destination_id for d in destinations],
        ),
    )
