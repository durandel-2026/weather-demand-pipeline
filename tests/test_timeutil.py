from datetime import datetime, timezone

import pytest

from wdp.timeutil import ieso_hour_ending_to_utc_start, parse_eccc_utc

UTC = timezone.utc


def test_hour_ending_1_starts_at_0500_utc():
    assert ieso_hour_ending_to_utc_start("2024-01-01", 1) == datetime(2024, 1, 1, 5, tzinfo=UTC)


def test_hour_ending_24_rolls_into_next_utc_day():
    assert ieso_hour_ending_to_utc_start("2024-01-01", 24) == datetime(2024, 1, 2, 4, tzinfo=UTC)


def test_summer_has_no_dst_shift():
    # Fixed EST on purpose: July hour 1 is still 05:00 UTC.
    assert ieso_hour_ending_to_utc_start("2024-07-01", 1) == datetime(2024, 7, 1, 5, tzinfo=UTC)


def test_every_day_has_24_distinct_hours():
    stamps = {ieso_hour_ending_to_utc_start("2024-03-10", h) for h in range(1, 25)}
    assert len(stamps) == 24  # includes the spring-forward date: no gap, no repeat


@pytest.mark.parametrize("bad", [0, 25, -1])
def test_bad_hour_raises(bad):
    with pytest.raises(ValueError):
        ieso_hour_ending_to_utc_start("2024-01-01", bad)


@pytest.mark.parametrize("text", ["2024-01-01 05:00:00", "2024-01-01T05:00:00Z", "2024-01-01T05:00:00"])
def test_eccc_formats(text):
    assert parse_eccc_utc(text) == datetime(2024, 1, 1, 5, tzinfo=UTC)
