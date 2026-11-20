"""Market Twin dimensions and dynamics, lazily exported to avoid config/schema cycles."""

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from optivoyage.twin.catalog import Catalog, build_catalog
    from optivoyage.twin.simulator import TwinOutput, simulate

__all__ = ["Catalog", "TwinOutput", "build_catalog", "simulate"]


def __getattr__(name: str) -> object:
    if name in {"Catalog", "build_catalog"}:
        from optivoyage.twin import catalog

        return cast(object, getattr(catalog, name))
    if name in {"TwinOutput", "simulate"}:
        from optivoyage.twin import simulator

        return cast(object, getattr(simulator, name))
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
