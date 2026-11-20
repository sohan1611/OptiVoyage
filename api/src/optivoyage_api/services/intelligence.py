"""Validated response caches scoped to an application and active model version."""

from collections.abc import Callable
from threading import Lock
from typing import TypeVar, cast

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class IntelligenceCache:
    """Cache heatmap and metrics responses by resource and model version."""

    def __init__(self) -> None:
        self._responses: dict[tuple[str, str], BaseModel] = {}
        self._lock = Lock()

    def get(self, resource: str, version: str, build: Callable[[], T]) -> T:
        """Validate a response once per model version, serializing concurrent cache misses."""
        key = (resource, version)
        with self._lock:
            if key not in self._responses:
                self._responses[key] = build()
            return cast(T, self._responses[key])
