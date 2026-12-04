import datetime as dt

import pytest

pl = pytest.importorskip("polars")

from wdp.retrain_window import run_window, slice_years  # noqa: E402


def hours(*stamps):
    return pl.DataFrame({"hour_start_utc": [dt.datetime(*s, tzinfo=dt.timezone.utc) for s in stamps]})


def test_slice_years_starts_at_midnight_fixed_est_and_excludes_the_stop_year():
    m = hours((2022, 1, 1, 4), (2022, 1, 1, 5), (2022, 12, 31, 23), (2023, 1, 1, 4), (2023, 1, 1, 5))
    got = slice_years(m, 2022, 2023)["hour_start_utc"].to_list()
    assert [t.hour for t in got] == [5, 23, 4]          # 2022-01-01 05:00 UTC in, 04:00 out; 2023-01-01 05:00 out


def test_training_may_not_run_into_the_test_year():
    with pytest.raises(ValueError):
        run_window(hours((2023, 6, 1, 0)), 2023, 2019, 2024)
