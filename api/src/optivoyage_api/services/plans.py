"""Thread-safe bounded storage for completed planning responses."""

from collections import OrderedDict
from threading import Lock

from optivoyage_api.schemas.models import PlanResponse


class PlanCache:
    """Least-recently-used plan storage, isolated to one application lifespan."""

    def __init__(self, capacity: int = 50) -> None:
        self.capacity = capacity
        self._plans: OrderedDict[str, PlanResponse] = OrderedDict()
        self._lock = Lock()

    def put(self, plan: PlanResponse) -> None:
        """Retain a response and evict the least recently accessed plan when full."""
        with self._lock:
            self._plans[plan.plan_id] = plan
            self._plans.move_to_end(plan.plan_id)
            while len(self._plans) > self.capacity:
                self._plans.popitem(last=False)

    def get(self, plan_id: str) -> PlanResponse | None:
        """Read a response and refresh its recency, or return None for an unknown plan."""
        with self._lock:
            plan = self._plans.get(plan_id)
            if plan is not None:
                self._plans.move_to_end(plan_id)
            return plan
