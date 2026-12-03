"""Python calendar features on hand-checked dates (they must match the dbt mart's SQL)."""
from datetime import datetime, timezone

import pytest

pl = pytest.importorskip("polars")

from wdp.modeling import add_calendar_features, add_degrees  # noqa: E402


def frame(*stamps):
    return pl.DataFrame({"hour_start_utc": list(stamps)},
                        schema_overrides={"hour_start_utc": pl.Datetime("us", "UTC")})


def test_new_years_day_midnight_est_is_a_monday_holiday():
    # 2024-01-01 00:00 EST = 05:00 UTC; Monday; New Year's Day
    out = add_calendar_features(frame(datetime(2024, 1, 1, 5, tzinfo=timezone.utc)))
    assert out.row(0, named=True)["est_hour"] == 0
    assert out.row(0, named=True)["est_dow"] == 1
    assert out.row(0, named=True)["is_holiday"] is True


def test_utc_evening_is_still_the_same_est_day():
    # 2024-01-02 03:00 UTC = 2024-01-01 22:00 EST: still New Year's Day, hour 22
    r = add_calendar_features(frame(datetime(2024, 1, 2, 3, tzinfo=timezone.utc))).row(0, named=True)
    assert (r["est_hour"], r["est_dow"], r["is_holiday"]) == (22, 1, True)


def test_sunday_is_zero_and_an_ordinary_day_is_not_a_holiday():
    # 2024-03-10 12:00 UTC = 07:00 EST on a Sunday
    r = add_calendar_features(frame(datetime(2024, 3, 10, 12, tzinfo=timezone.utc))).row(0, named=True)
    assert (r["est_hour"], r["est_dow"], r["is_holiday"]) == (7, 0, False)


def test_repeated_november_hour_gives_two_different_utc_rows():
    a = datetime(2024, 11, 3, 5, tzinfo=timezone.utc)
    b = datetime(2024, 11, 3, 6, tzinfo=timezone.utc)
    out = add_calendar_features(frame(a, b))
    assert out["est_hour"].to_list() == [0, 1]  # fixed EST has no repeated hour


def test_degrees_around_18():
    out = add_degrees(pl.DataFrame({"temp_c": [-5.0, 18.0, 30.0]}))
    assert out["heating_degrees"].to_list() == [23.0, 0.0, 0.0]
    assert out["cooling_degrees"].to_list() == [0.0, 0.0, 12.0]
