"""Timezone-aware weekly schedule evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True, slots=True)
class WeeklySchedule:
    """A weekly time window.

    Weekdays use datetime.weekday(): Monday is 0 and Sunday is 6.
    For overnight windows, the selected weekday is the day on which the
    window starts. The start is inclusive and the end is exclusive.
    """

    enabled: bool = True
    active_days: frozenset[int] = frozenset(range(7))
    start_time: time = time(2, 30)
    end_time: time = time(7, 30)
    timezone_name: str = "Asia/Kolkata"

    def __post_init__(self) -> None:
        if not self.active_days:
            raise ValueError("At least one active weekday must be selected.")
        if any(day < 0 or day > 6 for day in self.active_days):
            raise ValueError("Weekdays must be integers from 0 (Monday) to 6 (Sunday).")
        if self.start_time == self.end_time:
            raise ValueError("Start time and end time cannot be equal.")
        try:
            ZoneInfo(self.timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {self.timezone_name}") from exc

    def is_active(self, moment: datetime) -> bool:
        """Return whether an aware datetime falls inside this schedule."""
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("Schedule evaluation requires a timezone-aware datetime.")
        if not self.enabled:
            return False

        local_moment = moment.astimezone(ZoneInfo(self.timezone_name))
        local_time = local_moment.timetz().replace(tzinfo=None)
        weekday = local_moment.weekday()

        if self.start_time < self.end_time:
            return (
                weekday in self.active_days
                and self.start_time <= local_time < self.end_time
            )

        if local_time >= self.start_time:
            return weekday in self.active_days

        previous_weekday = (local_moment - timedelta(days=1)).weekday()
        return local_time < self.end_time and previous_weekday in self.active_days
