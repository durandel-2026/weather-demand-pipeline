"""The split must be by time, with no overlap and nothing lost."""
from datetime import datetime, timedelta, timezone

import pytest

pl = pytest.importorskip("polars")

from wdp import config  # noqa: E402
from wdp.split import time_split  # noqa: E402


def frame(start, hours):
    stamps = [start + timedelta(hours=i) for i in range(hours)]
    return pl.DataFrame({"hour_start_utc": stamps, "x": list(range(hours))},
                        schema_overrides={"hour_start_utc": pl.Datetime("us", "UTC")})


def test_every_train_hour_is_before_every_test_hour():
    df = frame(config.TEST_START_UTC - timedelta(hours=50), 100).sample(fraction=1.0, shuffle=True, seed=1)
    train, test = time_split(df)  # input order must not matter
    assert train["hour_start_utc"].max() < test["hour_start_utc"].min()


def test_no_rows_lost_or_shared():
    df = frame(config.TEST_START_UTC - timedelta(hours=50), 100)
    train, test = time_split(df)
    assert train.height + test.height == df.height
    assert set(train["x"]).isdisjoint(set(test["x"]))


def test_cut_hour_belongs_to_test():
    df = frame(config.TEST_START_UTC - timedelta(hours=1), 2)
    train, test = time_split(df)
    assert train.height == 1 and test.height == 1
    assert test["hour_start_utc"][0] == config.TEST_START_UTC


def test_cut_is_start_of_2023_est():
    assert config.TEST_START_UTC == datetime(2023, 1, 1, 5, tzinfo=timezone.utc)


def test_empty_side_is_an_error():
    with pytest.raises(ValueError):
        time_split(frame(config.TEST_START_UTC - timedelta(hours=10), 5))  # all train
