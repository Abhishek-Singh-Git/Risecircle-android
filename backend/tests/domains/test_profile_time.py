"""Unit tests for civil time resolution, DST 23h/25h days, date-line travel, and 24h edits."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.core.time.civil import (
    FakeClock,
    edit_deadline_open,
    local_date_at,
    local_day_window,
    resolve_local_boundary,
    schedule_zone_change,
    validate_iana_zone,
)


def test_kolkata_new_york_apia_and_leap_day() -> None:
    # India midnight (+05:30)
    kol_start, kol_end = local_day_window(date(2026, 12, 13), "Asia/Kolkata")
    assert kol_end - kol_start == timedelta(hours=24)
    assert kol_start == datetime(2026, 12, 12, 18, 30, tzinfo=UTC)

    # New York 23-hour spring-forward DST day (2026-03-08) & 25-hour fall-back DST day (2026-11-01)
    spring_start, spring_end = local_day_window(date(2026, 3, 8), "America/New_York")
    assert spring_end - spring_start == timedelta(hours=23)
    fall_start, fall_end = local_day_window(date(2026, 11, 1), "America/New_York")
    assert fall_end - fall_start == timedelta(hours=25)

    # Repeated boundary resolves once at earlier offset (fold=0): Sao Paulo 2018-11-04 midnight DST
    # or Cuba 2026-11-01 00:00 fold=0.
    cuba_midnight = resolve_local_boundary(date(2026, 11, 1), "America/Havana")
    assert cuba_midnight.astimezone(ZoneInfo("America/Havana")).fold == 0

    # Pacific/Apia skipped 2011-12-30 when jumping across the International Date Line.
    apia_start, apia_end = local_day_window(date(2011, 12, 30), "Pacific/Apia")
    assert apia_end > apia_start

    # Leap day 2024-02-29
    leap_start, leap_end = local_day_window(date(2024, 2, 29), "UTC")
    assert leap_end - leap_start == timedelta(hours=24)
    assert local_date_at(FakeClock(leap_start).now(), "UTC") == date(2024, 2, 29)


def test_schedule_zone_change_and_24h_edit_window() -> None:
    # Friday 2026-12-11 10:00 UTC in Pacific/Apia (+13:00) -> current week ends Monday 2026-12-14.
    now_utc = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    eff, target_d, gap = schedule_zone_change(
        now_utc,
        current_zone="Pacific/Apia",
        new_zone="America/New_York",
        max_credited_date=date(2026, 12, 14),
    )
    # New York is behind Apia; at Apia's Monday 00:00, NY is Sunday 2026-12-13 <= 2026-12-14!
    # So D03 freezes prior credits and advances to first unused date 2026-12-15.
    assert target_d == date(2026, 12, 15)
    assert gap >= 1
    assert eff >= datetime(2026, 12, 13, 11, 0, tzinfo=UTC)

    # Strictly before logged_at + 24h elapsed UTC.
    logged = datetime(2026, 12, 13, 0, 0, tzinfo=UTC)
    assert edit_deadline_open(logged, logged + timedelta(hours=23, minutes=59, seconds=59))
    assert not edit_deadline_open(logged, logged + timedelta(hours=24))

    with pytest.raises(HTTPException) as err:
        validate_iana_zone("Invalid/Timezone")
    assert err.value.status_code == 422
