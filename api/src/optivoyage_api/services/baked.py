"""Disk-backed demo responses without runtime tree explainers or frontier computation."""

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

from optivoyage import __version__
from optivoyage.pipeline.planning import PlanningContext
from optivoyage_api.errors import ProblemError
from optivoyage_api.schemas.analytics import FrontierRequest
from optivoyage_api.schemas.intelligence import Driver, ItemForecast
from optivoyage_api.services.frontiers import FrontierBundle


def frontier_key(body: FrontierRequest) -> str:
    """Normalize omitted defaults and the equivalent single base-budget multiplier."""
    payload = body.model_dump(mode="json")
    payload["budget_multipliers"] = payload["budget_multipliers"] or [1.0]
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def item_filename(product_id: str) -> str:
    """Map an arbitrary product identifier to a safe fixed-size JSON basename."""
    return hashlib.sha256(product_id.encode()).hexdigest() + ".json"


class BakedItem(BaseModel):
    """Shared product history/quantiles and local drivers for every forecast horizon week."""

    forecast: ItemForecast
    drivers: dict[date, list[Driver]]


class BakedManifest(BaseModel):
    """Identity and supported requests; large responses stay on disk until requested."""

    engine_version: str
    dataset_hash: str
    model_info: dict[str, str]
    seed: int
    frontier_request: FrontierRequest
    products: int
    explanations: int


def unavailable(detail: str) -> ProblemError:
    """Describe a request outside the immutable free-hosting demo artifacts."""
    return ProblemError(
        503,
        "Free demo limit",
        f"Free-hosting limit: {detail} Use the baked defaults or upgrade to a 2 GB instance with the normal profile.",
    )


class BakedStore:
    """Read one compact response at a time; retain neither explanations nor frontier plans."""

    def __init__(self, root: Path, context: PlanningContext, seed: int) -> None:
        self.path = root / "demo"
        self.manifest = BakedManifest.model_validate_json(
            (self.path / "manifest.json").read_bytes()
        )
        if (
            self.manifest.engine_version != __version__
            or self.manifest.dataset_hash != context.store.path.name
            or self.manifest.model_info != context.model_info()
        ):
            raise RuntimeError(
                "Baked demo responses do not match this model/dataset; rebuild the image"
            )
        self.seed = seed

    def item(self, product_id: str, driver_week: date | None) -> ItemForecast:
        """Return the normal item payload for a baked product/week without SHAP imports."""
        path = self.path / "items" / item_filename(product_id)
        if not path.is_file():
            raise unavailable("This item's forecast explanation was not baked.")
        item = BakedItem.model_validate_json(path.read_bytes())
        week = driver_week if driver_week is not None else item.forecast.driver_week
        if week not in item.drivers:
            raise unavailable("This forecast explanation week was not baked.")
        return item.forecast.model_copy(update={"driver_week": week, "drivers": item.drivers[week]})

    def require_frontier(self, body: FrontierRequest) -> None:
        """Reject unsupported frontier constraints before a job is submitted."""
        if self.seed != self.manifest.seed or frontier_key(body) != frontier_key(
            self.manifest.frontier_request
        ):
            raise unavailable("Custom budget-risk frontier parameters were not baked.")

    def frontier(self) -> FrontierBundle:
        """Read the baked frontier and linked plans for the existing job/persistence flow."""
        bundle = FrontierBundle.model_validate_json((self.path / "frontier.json").read_bytes())
        identifiers = {plan.plan_id: str(uuid4()) for plan in bundle.plans}
        now = datetime.now(UTC)
        bundle.plans = [
            plan.model_copy(update={"plan_id": identifiers[plan.plan_id], "created_at": now})
            for plan in bundle.plans
        ]
        bundle.frontier = bundle.frontier.model_copy(
            update={
                "frontier_id": str(uuid4()),
                "points": [
                    point.model_copy(update={"plan_id": identifiers[point.plan_id]})
                    for point in bundle.frontier.points
                ],
            }
        )
        return bundle
