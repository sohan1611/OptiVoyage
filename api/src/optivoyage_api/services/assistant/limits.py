"""In-process chat admission and shared outbound endpoint quota."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil

from fastapi import HTTPException

from optivoyage_api.settings import Settings


@dataclass(slots=True)
class _ClientUsage:
    minute: datetime
    minute_count: int = 0
    day_count: int = 0


def _limited(limit: str, until: datetime, now: datetime) -> HTTPException:
    return HTTPException(
        429,
        f"Assistant rate limit exceeded: {limit}.",
        headers={"Retry-After": str(max(1, ceil((until - now).total_seconds())))},
    )


class ChatLimits:
    """Track client requests and outbound attempts on one application event loop."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._day: datetime | None = None
        self._calls = 0
        self._clients: dict[str, _ClientUsage] = {}

    def _check_server(self, now: datetime) -> None:
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if day != self._day:
            self._day = day
            self._calls = 0
            self._clients.clear()
        if self._calls >= self._settings.assistant_server_per_day:
            raise _limited("server per day", day + timedelta(days=1), now)

    def admit(self, identifier: str, now: datetime) -> None:
        """Count an incoming chat in fixed UTC minute and calendar day windows."""
        self._check_server(now)
        minute = now.replace(second=0, microsecond=0)
        usage = self._clients.setdefault(identifier, _ClientUsage(minute))
        if usage.day_count >= self._settings.assistant_per_client_per_day:
            day = minute.replace(hour=0, minute=0)
            raise _limited("client per day", day + timedelta(days=1), now)
        if minute != usage.minute:
            usage.minute = minute
            usage.minute_count = 0
        if usage.minute_count >= self._settings.assistant_per_client_per_minute:
            raise _limited("client per minute", minute + timedelta(minutes=1), now)
        usage.minute_count += 1
        usage.day_count += 1

    def charge_endpoint(self, now: datetime) -> None:
        """Reserve one UTC daily endpoint attempt, including fallbacks and tool rounds."""
        self._check_server(now)
        self._calls += 1
