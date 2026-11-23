"""Transport adaptation of the shared observed-only pickup estimator."""

from optivoyage.demand.remaining import PickupProfile, fit_pickup_profiles
from optivoyage.ops.models import PickupPoint

__all__ = ["PickupProfile", "fit_pickup_profiles", "pickup_point"]


def pickup_point(profile: PickupProfile, lead: int, total: float, on_books: int) -> PickupPoint:
    """Return pickup bands and final net demand from the shared remaining estimator."""
    lower, share, upper = profile.fractions[min(lead, len(profile.fractions) - 1)]
    return PickupPoint(
        lead,
        on_books,
        total * lower,
        total * share,
        total * upper,
        on_books + profile.remaining(lead, total, on_books),
    )
