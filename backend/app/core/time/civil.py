"""Shared server clock and DST/travel-safe IANA civil-time resolution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from fastapi import HTTPException

_VALID_ZONES = frozenset(z for z in available_timezones() if z != "localtime")
EDIT_WINDOW = timedelta(hours=24)


class Clock(Protocol):
    def now(self) -> datetime: ...


@dataclass(frozen=True, slots=True)
class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class FakeClock:
    current: datetime

    def __post_init__(self) -> None:
        if self.current.tzinfo is None:
            raise ValueError("FakeClock requires tz-aware datetime")

    def now(self) -> datetime:
        return self.current.astimezone(UTC)


def validate_iana_zone(zone: str) -> ZoneInfo:
    if zone not in _VALID_ZONES:
        raise HTTPException(422)
    try:
        return ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise HTTPException(422) from None


def resolve_local_boundary(local_date: date, zone: str) -> datetime:
    """Resolve local midnight: first valid instant on gap, earlier offset (fold=0) on repeat."""
    tz = validate_iana_zone(zone)
    naive = datetime(local_date.year, local_date.month, local_date.day, 0, 0, 0)
    candidate = naive.replace(tzinfo=tz, fold=0)
    utc_dt = candidate.astimezone(UTC)
    roundtrip = utc_dt.astimezone(tz)
    if (
        roundtrip.year == naive.year
        and roundtrip.month == naive.month
        and roundtrip.day == naive.day
        and roundtrip.hour == naive.hour
        and roundtrip.minute == naive.minute
    ):
        return utc_dt

    # Non-existent local midnight (spring-forward or date-line skip like Pacific/Apia 2011-12-30).
    # Scan forward minute-by-minute in UTC from an earlier anchor to find first valid instant
    # on or after local_date 00:00 in this zone.
    anchor = datetime(
        local_date.year, local_date.month, local_date.day, 0, 0, tzinfo=UTC
    ) - timedelta(hours=18)
    for step in range(48 * 60):
        probe_utc = anchor + timedelta(minutes=step)
        probe_local = probe_utc.astimezone(tz)
        if probe_local.date() >= local_date:
            return probe_utc
    raise ValueError(f"unable to resolve boundary for {local_date} in {zone}")


def local_day_window(local_date: date, zone: str) -> tuple[datetime, datetime]:
    """Return half-open [start_utc, end_utc) for a civil date in zone."""
    start_utc = resolve_local_boundary(local_date, zone)
    end_utc = resolve_local_boundary(local_date + timedelta(days=1), zone)
    if end_utc <= start_utc:
        # Handle skipped calendar day (e.g. Pacific/Apia 2011-12-30) by advancing to next valid day.
        probe = local_date + timedelta(days=2)
        while end_utc <= start_utc:
            end_utc = resolve_local_boundary(probe, zone)
            probe += timedelta(days=1)
    return start_utc, end_utc


def local_date_at(instant: datetime, zone: str) -> date:
    if instant.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    tz = validate_iana_zone(zone)
    return instant.astimezone(tz).date()


def competition_week_key(local_date: date) -> str:
    iso = local_date.isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def current_week_bounds(now_utc: datetime, zone: str) -> tuple[str, datetime, datetime]:
    """Return (week_key, week_start_utc, week_end_utc) for Monday..Monday competition week."""
    today = local_date_at(now_utc, zone)
    monday = today - timedelta(days=today.weekday())
    next_monday = monday + timedelta(days=7)
    return (
        competition_week_key(today),
        resolve_local_boundary(monday, zone),
        resolve_local_boundary(next_monday, zone),
    )


def schedule_zone_change(
    now_utc: datetime,
    current_zone: str,
    new_zone: str,
    max_credited_date: date | None = None,
) -> tuple[datetime, date, int]:
    """Schedule new_zone after current competition week; prevent overlapping credited dates."""
    validate_iana_zone(current_zone)
    validate_iana_zone(new_zone)
    _, _, week_end_utc = current_week_bounds(now_utc, current_zone)
    target_local_date = local_date_at(week_end_utc, new_zone)
    travel_gap_days = 0
    if max_credited_date is not None and target_local_date <= max_credited_date:
        resume_date = max_credited_date + timedelta(days=1)
        travel_gap_days = (resume_date - target_local_date).days
        target_local_date = resume_date
    effective_at = resolve_local_boundary(target_local_date, new_zone)
    if effective_at < week_end_utc:
        # Ensure effective_at is never before the end of the current competition week.
        target_local_date += timedelta(days=1)
        travel_gap_days += 1
        effective_at = resolve_local_boundary(target_local_date, new_zone)
    return effective_at, target_local_date, travel_gap_days


def edit_deadline_open(logged_at: datetime, now_utc: datetime) -> bool:
    """Edits are allowed strictly before logged_at + 24 elapsed UTC hours."""
    if logged_at.tzinfo is None or now_utc.tzinfo is None:
        raise ValueError("datetimes must be timezone-aware")
    return now_utc.astimezone(UTC) < logged_at.astimezone(UTC) + EDIT_WINDOW
