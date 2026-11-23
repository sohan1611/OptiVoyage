"""Common purchase-capacity distributions for calibrated net arrivals."""

import numpy as np
import pandas as pd

from optivoyage.demand.baseline import QUANTILE_COLUMNS
from optivoyage.optimize.distributions import QuantileDistributions


def purchase_distributions(items: pd.DataFrame) -> QuantileDistributions:
    """Return net-demand marginals with observed acquired-booking survival capacity.

    Expected final sales are E[min(D_net, retention*quantity)]. Demand is already
    net of market cancellations; the capacity limit separately represents units
    cancelled after the purchased block has filled and unable to book again.
    """
    retention = items["sales_retention"].to_numpy(float) if "sales_retention" in items else 1.0
    return QuantileDistributions(items[QUANTILE_COLUMNS].to_numpy(dtype=np.float64), retention)
