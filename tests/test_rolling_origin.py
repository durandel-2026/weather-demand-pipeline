from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from wdp.rolling_origin import error_split, window, year_start


def _mart():
    start = datetime(2015, 1, 1, tzinfo=timezone.utc)
    hours = [start + timedelta(days=d) for d in range(0, 365 * 5)]   # one row a day, 2015-2019
    return pl.DataFrame({"hour_start_utc": hours}).with_columns(pl.col("hour_start_utc").dt.replace_time_zone("UTC"))


def test_train_is_strictly_before_test_and_test_is_one_calendar_year():
    train, test = window(_mart(), 2018)
    assert train["hour_start_utc"].max() < test["hour_start_utc"].min()
    assert train["hour_start_utc"].max() < year_start(2018)
    assert test["hour_start_utc"].min() >= year_start(2018) and test["hour_start_utc"].max() < year_start(2019)


def test_training_cannot_run_into_the_test_year():
    with pytest.raises(ValueError):
        window(_mart(), 2017, train_end_year=2018)


def test_error_split_separates_bias_from_spread():
    actual = pl.Series([10.0, 12.0, 14.0, 16.0])
    predicted = actual - 3.0 + pl.Series([1.0, -1.0, 1.0, -1.0])   # off by +3 on average, +-1 around it
    out = error_split(actual, predicted)
    assert out["bias_mw"] == pytest.approx(3.0)
    assert out["rmse_without_bias_mw"] == pytest.approx(1.0)
    assert out["rmse_mw"] == pytest.approx((9 + 1) ** 0.5)
