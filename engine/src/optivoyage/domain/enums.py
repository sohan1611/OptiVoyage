"""String-valued categories shared by curated entities and table contracts."""

from enum import StrEnum


class ProductKind(StrEnum):
    HOTEL_ROOM = "hotel_room"
    FLIGHT_BLOCK = "flight_block"


class DestinationType(StrEnum):
    BEACH = "beach"
    HILL = "hill"
    HERITAGE = "heritage"
    SPIRITUAL = "spiritual"
    CITY = "city"
    ISLAND = "island"
    BACKWATER = "backwater"
    DESERT = "desert"


class Region(StrEnum):
    NORTH_INDIA = "north_india"
    WEST_INDIA = "west_india"
    SOUTH_INDIA = "south_india"
    EAST_INDIA = "east_india"
    NORTHEAST_INDIA = "northeast_india"
    ISLANDS_INDIA = "islands_india"
    MIDDLE_EAST = "middle_east"
    SOUTHEAST_ASIA = "southeast_asia"
    SOUTH_ASIA = "south_asia"
    CENTRAL_ASIA = "central_asia"


class RoomType(StrEnum):
    STANDARD = "standard"
    DELUXE = "deluxe"


class SupplierKind(StrEnum):
    HOTEL_GROUP = "hotel_group"
    AIRLINE = "airline"


class PaymentTerms(StrEnum):
    PREPAID = "prepaid"
    DEFERRED = "deferred"


class EventKind(StrEnum):
    NATIONAL_HOLIDAY = "national_holiday"
    FESTIVAL = "festival"
    LONG_WEEKEND = "long_weekend"
    SCHOOL_VACATION = "school_vacation"
    DESTINATION_EVENT = "destination_event"


class EventScope(StrEnum):
    ALL = "all"
    REGION = "region"
    DESTINATION = "destination"
