from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest

from convomitra.core.schedule import WeeklySchedule


IST = ZoneInfo("Asia/Kolkata")


def test_default_schedule_uses_ist_and_configured_hours() -> None:
    schedule = WeeklySchedule()
    assert schedule.timezone_name == "Asia/Kolkata"
    assert schedule.start_time == time(2, 30)
    assert schedule.end_time == time(7, 30)
    assert schedule.active_days == frozenset(range(7))


def test_start_is_inclusive_and_end_is_exclusive() -> None:
    schedule = WeeklySchedule()
    assert schedule.is_active(datetime(2026, 12, 3, 2, 30, tzinfo=IST))
    assert schedule.is_active(datetime(2026, 12, 3, 7, 29, 59, tzinfo=IST))
    assert not schedule.is_active(datetime(2026, 12, 3, 7, 30, tzinfo=IST))


def test_schedule_respects_selected_weekdays() -> None:
    schedule = WeeklySchedule(active_days=frozenset({0}))
    monday = datetime(2026, 11, 30, 4, 0, tzinfo=IST)
    tuesday = datetime(2026, 12, 1, 4, 0, tzinfo=IST)
    assert schedule.is_active(monday)
    assert not schedule.is_active(tuesday)


def test_disabled_schedule_is_never_active() -> None:
    schedule = WeeklySchedule(enabled=False)
    assert not schedule.is_active(datetime(2026, 12, 3, 4, 0, tzinfo=IST))


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        WeeklySchedule().is_active(datetime(2026, 12, 3, 4, 0))


def test_invalid_equal_times_are_rejected() -> None:
    with pytest.raises(ValueError, match="cannot be equal"):
        WeeklySchedule(start_time=time(8), end_time=time(8))


def test_overnight_window_uses_day_on_which_it_starts() -> None:
    schedule = WeeklySchedule(
        active_days=frozenset({0}),
        start_time=time(22),
        end_time=time(2),
    )
    monday_night = datetime(2026, 11, 30, 23, 0, tzinfo=IST)
    tuesday_early = datetime(2026, 12, 1, 1, 30, tzinfo=IST)
    tuesday_night = datetime(2026, 12, 1, 23, 0, tzinfo=IST)
    assert schedule.is_active(monday_night)
    assert schedule.is_active(tuesday_early)
    assert not schedule.is_active(tuesday_night)
