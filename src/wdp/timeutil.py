"""Time conventions, in one place.

ASSUMPTIONS (verify against real files, then update tests):
- IESO 'Hour' is hour-ENDING, 1..24, in fixed EST (UTC-5, no daylight saving).
  So hour 1 on a date covers 00:00-01:00 EST, i.e. starts at 05:00 UTC.
- ECCC UTC_DATE is an ISO-like timestamp in UTC for the observation hour.

Everything downstream joins on UTC hour starts.
"""
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
EST = timezone(timedelta(hours=-5))  # fixed offset, deliberately no DST


def ieso_hour_ending_to_utc_start(date_str: str, hour_ending: int) -> datetime:
    """'2024-01-01', 1 -> 2024-01-01 05:00 UTC (start of that demand hour)."""
    if not 1 <= int(hour_ending) <= 24:
        raise ValueError(f"hour-ending out of range: {hour_ending}")
    day = datetime.strptime(date_str.strip(), "%Y-%m-%d").replace(tzinfo=EST)
    return (day + timedelta(hours=int(hour_ending) - 1)).astimezone(UTC)


def parse_eccc_utc(value: str) -> datetime:
    """'2024-01-01 05:00:00' or '2024-01-01T05:00:00Z' -> aware UTC datetime."""
    cleaned = value.strip().replace("T", " ").rstrip("Z")[:19]
    return datetime.strptime(cleaned, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
