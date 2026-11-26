"""Gross hotel booking lead distributions on whole-week bins."""

import numpy as np
import numpy.typing as npt
import pandas as pd

from optivoyage.config.models import EMPIRICAL_HOTEL_MAX_LEAD_WEEKS
from optivoyage.twin.catalog import Catalog

HOTEL_LEAD_BIN_EDGES = (0, 1, 2, 4, 8, 12, 16, 20, 26, 32, 39, 46, 52, 53)

# Hotel Booking Demand (Portugal, 2015-2017), all reserved room-nights, including
# cancellations. Lead adds the night offset to reservation lead days, rounded
# down to weeks. The final bin includes every night at 52 weeks or more.
HOTEL_LEAD_COUNTS = (
    # Resort Hotel, October-March; also used for international hotels.
    (8432, 4422, 6380, 11179, 6577, 5130, 4033, 5194, 3486, 2049, 2261, 1036, 1386),
    # Resort Hotel, April-September.
    (4883, 3285, 5913, 11278, 10387, 10732, 10188, 16802, 14070, 12284, 6149, 4112, 1353),
    # City Hotel, October-March.
    (8965, 7160, 12096, 20729, 12876, 8094, 4746, 4662, 3311, 3183, 3231, 1283, 2285),
    # City Hotel, April-September.
    (8594, 6078, 9759, 15036, 15555, 15822, 14498, 20713, 13564, 7991, 8220, 3742, 4063),
)


def hotel_lead_probabilities(hotels: Catalog, weeks: pd.DatetimeIndex) -> npt.NDArray[np.float64]:
    """Return per-week probability mass with axes [lead, hotel product, stay Monday]."""
    attributes = hotels.destinations.set_index("destination_id").loc[
        hotels.products["destination_id"]
    ]
    city = attributes["dest_type"].eq("city") & ~attributes["is_international"]
    summer = (weeks.quarter == 2) | (weeks.quarter == 3)
    group = 2 * city.to_numpy(dtype=np.int64)[:, None] + summer[None, :]
    widths = np.diff(HOTEL_LEAD_BIN_EDGES)
    counts = np.asarray(HOTEL_LEAD_COUNTS, dtype=np.float64)
    weights = np.repeat(counts / counts.sum(axis=1, keepdims=True) / widths, widths, axis=1)
    assert weights.shape[1] == EMPIRICAL_HOTEL_MAX_LEAD_WEEKS + 1
    return np.asarray(weights.T[:, group], dtype=np.float64)
