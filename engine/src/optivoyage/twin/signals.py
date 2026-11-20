"""Destination-level leading search-interest signals derived from latent demand."""

import numpy as np
import pandas as pd

from optivoyage.twin.catalog import Catalog
from optivoyage.twin.demand import FloatArray


def trend_index(
    catalog: Catalog, weeks: pd.DatetimeIndex, expected: FloatArray, rng: np.random.Generator
) -> pd.DataFrame:
    """Return noisy dimensionless interest per destination/week, leading lambda by 2-6 weeks.

    Normalize destination mean unit demand to 100 before shifting. Out-of-horizon
    lookups reuse the final demand level; the per-week measurement noise remains independent.
    """
    destinations, products = catalog.destinations, catalog.products
    dynamics = catalog.config.dynamics
    membership = (
        destinations["destination_id"].to_numpy()[:, None]
        == products["destination_id"].to_numpy()[None, :]
    )
    counts = membership.sum(axis=1, keepdims=True)
    means = np.asarray(membership @ expected / counts, dtype=np.float64)
    normalized = 100 * means / means.mean(axis=1, keepdims=True)
    low, high = dynamics.trend_lead_weeks
    shift = rng.integers(low, high + 1, size=len(destinations))
    indices = np.minimum(np.arange(len(weeks))[None, :] + shift[:, None], len(weeks) - 1)
    signal = np.take_along_axis(normalized, indices, axis=1) * rng.lognormal(
        sigma=dynamics.trend_noise_sigma, size=normalized.shape
    )
    return pd.DataFrame(
        {
            "destination_id": np.repeat(destinations["destination_id"].to_numpy(), len(weeks)),
            "week": np.tile(weeks.to_numpy(), len(destinations)),
            "index": signal.ravel(),
        }
    )
