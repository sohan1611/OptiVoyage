"""Whole-lot minimum order validation for locked quantities."""

import pandas as pd
import pytest

from optivoyage.optimize.locks import locked_minimums


def test_lock_must_meet_rounded_activation_minimum() -> None:
    items = pd.DataFrame(
        {"offer_id": ["offer-1"], "lot_size": [5], "min_units": [6], "available_units": [30]}
    )
    with pytest.raises(
        ValueError,
        match="locked_quantities for offer-1 is below the offer's minimum order of 10 units",
    ):
        locked_minimums(items, {"offer-1": 5})
    assert locked_minimums(items, {"offer-1": 0}) is None
    minimums = locked_minimums(items, {"offer-1": 10})
    assert minimums is not None
    assert minimums.tolist() == [10]
